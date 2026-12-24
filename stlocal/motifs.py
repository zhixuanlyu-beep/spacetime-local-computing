"""Sealed two-operation subgraphs and a small compositional workload language."""
from dataclasses import dataclass
from hashlib import sha256
from itertools import product

from .components import Builder, Program
from .evidence import canonical
from .logic import bit_rows, bits_of, check_bits
from .resident import Resident, State


def build_program(pair, library):
    builder = Builder(3, library)
    first = builder.add(f"binary_{pair[0]:02d}", 0, 1)
    second = builder.add(f"binary_{pair[1]:02d}", first, 2)
    return builder.finish(second)


def function(pair, a, b, c):
    left = (pair[0] >> (2*a+b)) & 1
    return (pair[1] >> (2*left+c)) & 1


@dataclass(frozen=True)
class Recipe:
    key: int
    masks: tuple
    program: Program
    paths: tuple

    def record(self):
        digest = sha256(canonical([self.program.witnesses, self.paths,
                                   [g.as_list() for g in self.program.gates]])).hexdigest()
        return {"key": self.key, "masks": list(self.masks), "digest": digest,
                "gates": len(self.program.gates), "contacts": sum(map(len, self.paths))}

    def verify(self, device):
        p = device.program
        if (p != self.program or device.count != 1 or device.net.paths != self.paths
                or device.net.gates != self.program.gates):
            raise ValueError("mismatched installed layout")


def recipes(cfg, library):
    result = []
    for key, masks in enumerate(cfg["masks"]):
        p = build_program(masks, library)
        result.append(Recipe(key, tuple(masks), p, p.net().paths))
    return tuple(result)


def invoke(device, inputs, target):
    """A single packet on a real M3 cyclic gate table, including all return edges."""
    p = device.program
    check_bits(inputs, p.inputs)
    start = State((0,)*p.scratch + inputs + (target,), (0,)*p.width)
    end, trace, audit = device.run(start, "fifo")
    if end.data[:-1] != start.data[:-1] or audit["clean_returns"] != p.scratch:
        raise ValueError("unclean invocation")
    # External diagnostic. It is never consulted when picking a cache occupant.
    back, reverse, _ = device.run(State(end.data, device.ends), "lifo", True)
    if back != start or len(reverse) != len(trace):
        raise ValueError("subgraph inverse failed")
    return end.data[-1], audit


def certify(catalog):
    probes = events = 0
    for record in catalog:
        chip = Resident(record.program, 1)
        record.verify(chip)
        for a, b, c, y in bit_rows(4):
            output, _ = invoke(chip, (a, b, c), y)
            if output != y ^ function(record.masks, a, b, c):
                raise ValueError("invalid program truth table")
            probes += 1
            events += 2 * (chip.ng + chip.program.width)
    return {"probes": probes, "forward_and_inverse_events": events}


# Each row has three sources and one target. The two intermediate bits in
# fork and cascade (one in pair) are uncomputed by repeating the prefix.
WIRING = {
    "pair": (5, ((0, 1, 2, 5), (5, 3, 4, 6))),
    "fork": (6, ((0, 1, 2, 6), (0, 3, 4, 7), (6, 7, 5, 8))),
    "cascade": (7, ((0, 1, 2, 7), (7, 3, 4, 8), (8, 5, 6, 9))),
}


@dataclass(frozen=True)
class Job:
    shape: str
    keys: tuple
    inputs: tuple
    target: int

    def __post_init__(self):
        width, steps = WIRING[self.shape]
        check_bits(self.inputs, width)
        check_bits((self.target,), 1)
        if len(self.keys) != len(steps) or any(type(q) is not int or q not in range(6) for q in self.keys):
            raise ValueError("invalid motif key")

    @property
    def scratch(self):
        return len(self.keys) - 1

    def frame(self):
        return list(self.inputs) + [0]*self.scratch + [self.target]

    def operations(self):
        prefix = tuple(zip(self.keys, WIRING[self.shape][1], strict=True))
        return prefix + prefix[-2::-1]

    def expected(self, catalog):
        def call(i, a, b, c):
            return function(catalog[self.keys[i]].masks, a, b, c)

        data = self.inputs
        first = call(0, *data[:3])
        if self.shape == "pair":
            bit = call(1, first, data[3], data[4])
        elif self.shape == "fork":
            bit = call(2, first, call(1, data[0], data[3], data[4]), data[5])
        else:
            bit = call(2, call(1, first, data[3], data[4]), data[5], data[6])
        return bit ^ self.target


def workload(shape, patterns, repeat, count):
    size = WIRING[shape][0] + 1
    jobs = []
    for i in range(count):
        keys = tuple(patterns[(i // repeat) % len(patterns)])
        data = bits_of(37*i + 13, size)
        jobs.append(Job(shape, keys, data[:-1], data[-1]))
    return tuple(jobs)


def workflow_census(shape, patterns, catalog):
    """Independent all-input check of the wiring using certified component functions."""
    total = 0
    for keys, data in product(patterns, bit_rows(WIRING[shape][0]+1)):
        job = Job(shape, tuple(keys), data[:-1], data[-1])
        frame = job.frame()
        for k, (a, b, c, y) in job.operations():
            frame[y] ^= function(catalog[k].masks, frame[a], frame[b], frame[c])
        if frame != job.frame()[:-1] + [job.expected(catalog)]:
            raise ValueError("wiring contract failed")
        total += 1
    return total
