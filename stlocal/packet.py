"""The seven wires attached to the moving F-W-F-C packet (M34).

A wave is a tuple of (basis, real, imag) with a common divisor sqrt(2**h).
All operations use unbounded integers. The path, matching, clock, marker,
and readout occupy bits 0, 1, 2..3, 4, and 5..6 respectively.
"""
from dataclasses import dataclass
from functools import lru_cache


def phase(x, y, turns):
    return ((x, y), (-y, x), (-x, -y), (y, -x))[turns % 4]


@dataclass(frozen=True)
class Wave:
    h: int
    terms: tuple

    def validate(self):
        indices = [v for v, _, _ in self.terms]
        if (type(self.h) is not int or self.h < 0 or indices != sorted(set(indices))
                or any(type(n) is not int for row in self.terms for n in row)
                or any(v not in range(128) or not (a or b) for v, a, b in self.terms)
                or sum(a*a + b*b for _, a, b in self.terms) != 1 << self.h):
            raise ValueError("invalid seven-wire state")
        return self

    def read(self, visits):
        """Weights of r = p + 2g at a C exit, denominator 4**(visits+1)."""
        result = [0]*4
        for v, a, b in self.terms:
            if v >> 5 != v & 3:
                raise ValueError("readout does not match p,g")
            result[v >> 5] += (a*a+b*b) << (2*visits+2-self.h)
        if sum(result) != 4**(visits+1):
            raise ArithmeticError("probability leak")
        return tuple(result)

    def split(self):
        """H on the path. Cancel powers of two to give the unique normal form."""
        sums = {}
        for v, a, b in self.terms:
            key = v & ~1
            row = sums.setdefault(key, [0, 0, 0, 0])
            sign = -1 if v & 1 else 1
            row[0] += a
            row[1] += b
            row[2] += sign*a
            row[3] += sign*b
        data = tuple((key+i, x, y) for key in sorted(sums)
                     for i, (x, y) in enumerate((sums[key][:2], sums[key][2:])) if x or y)
        if all((x | y) & 1 == 0 for _, x, y in data):
            return Wave(self.h-1, tuple((j, x//2, y//2) for j, x, y in data))
        return Wave(self.h+1, data)

    def gate(self, name, inverse=False):
        if name == "H":
            return self.split()
        table = wiring(name, inverse)
        out = []
        for v, x, y in self.terms:
            dest, turns = table[v]
            if turns:
                x, y = phase(x, y, turns)
            out.append((dest, x, y))
        return Wave(self.h, tuple(sorted(out)))


def prepare(clock="k1"):
    if clock == "z":
        return Wave(0, ((0, 1, 0),))
    if clock not in ("k0", "k1", "k2", "k3"):
        raise ValueError("invalid clock")
    return Wave(2, tuple((4*j, *phase(1, 0, -int(clock[1])*j)) for j in range(4)))


MATCH = (("F", "W"), ("W", "F"))


@lru_cache(maxsize=32)
def wiring(name, inverse):
    table = []
    sign = -1 if inverse else 1
    for value in range(128):
        p, g = value & 1, value >> 1 & 1
        target, turns = value, 0
        if name == "copy_p":
            target ^= p << 5
        elif name == "copy_g":
            target ^= g << 6
        elif name in ("u0", "u1"):
            target ^= int(name == "u1") << 1
        elif name in ("F", "W"):
            if MATCH[g][p] == name:
                target = (value & ~12) | ((value//4 + sign) % 4 << 2)
        elif name == "mark":
            target ^= p << 4
        elif name in ("q0", "q1", "q2", "q3"):
            turns = sign*int(name[1])*p
        elif name == "feed":
            target ^= p << 1
        else:
            raise ValueError("unknown local gate")
        table.append((target, turns))
    if len(set(dst for dst, _ in table)) != 128:
        raise ArithmeticError("wiring collision")
    return tuple(table)


# Real directed edges FW, WC, FC select these four events in that order.
OPEN, MIDDLE, SECOND, CLOSE = range(4)


@dataclass(frozen=True)
class Device:
    clock: str = "k1"
    q: int = 1
    marker: str = "off"
    cut: str = "none"

    def __post_init__(self):
        prepare(self.clock)
        if (type(self.q) is not int or self.q not in range(4)
                or self.marker not in ("off", "keep", "erase")
                or self.cut not in ("none", "matter", "clock", "feedback")):
            raise ValueError("invalid analyzer, marker or cut")

    @property
    def key(self):
        return f"{self.clock}/{self.q}/{self.marker}/{self.cut}"

    @lru_cache(maxsize=1024)
    def gates(self, label, u):
        if type(u) is not int or u not in (0, 1) or (u and label != OPEN):
            raise ValueError("unexpected carrier control")
        if label == OPEN:
            matter = () if self.cut == "matter" else ("u"+str(u),)
            return ("copy_g", "copy_p", *matter, "H", "F")
        if label == MIDDLE:
            return ("W",) if self.marker == "off" else ("W", "mark")
        if label == SECOND:
            return () if self.cut == "clock" else ("F",)
        if label == CLOSE:
            erase = ("mark",) if self.marker == "erase" else ()
            feed = () if self.cut == "feedback" else ("feed",)
            return (*erase, "q"+str(self.q), "H", *feed, "copy_p", "copy_g")
        raise ValueError("unexpected event")


@lru_cache(maxsize=32768)
def transform(wave, operations, back=False):
    peak = len(wave.terms)
    for op in (reversed(operations) if back else operations):
        wave = wave.gate(op, back)
        peak = max(peak, len(wave.terms))
    return wave.validate(), peak


def step(wave, device, instruction, back=False):
    label, drive = instruction
    result, peak = transform(wave, device.gates(label, drive), back)
    if label == OPEN and not back or label == CLOSE and back:
        if any(v >> 5 for v, _, _ in result.terms):
            raise ValueError("readout was not cleared")
    return result, peak
