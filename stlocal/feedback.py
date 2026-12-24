"""Two visits to a single mutable port matching.

Each wave has Gaussian-integer numerators and a common square-root denominator.
The next switch accepts an occupied spatial output port, never a probability,
a path-count formula, a sampled outcome or a comparison with a tolerance.
"""
from dataclasses import dataclass, replace
from functools import lru_cache
from math import sqrt

import numpy as np

from .geometry import Snapshot
from .interference import SHAPE
from .junction import Cut, Junction

ZERO = (0, 0)


def rotate(z, quarters):
    x, y = z
    return ((x, y), (-y, x), (-x, -y), (y, -x))[quarters % 4]


@dataclass(frozen=True)
class Wave:
    """Two blocks of 8 = four clock slots times two environmental values."""
    amplitudes: tuple
    denominator_squared: int

    def __post_init__(self):
        if (type(self.denominator_squared) is not int or self.denominator_squared <= 0
                or len(self.amplitudes) != 16
                or any(type(v) is not int for z in self.amplitudes for v in z)
                or sum(x*x + y*y for x, y in self.amplitudes) != self.denominator_squared):
            raise ValueError("not a normalized exact field")

    @staticmethod
    def source():
        clock = tuple(rotate((1, 0), -j // 2) if j % 2 == 0 else ZERO for j in range(8))
        return Wave(clock + (ZERO,) * 8, 4)

    def mix(self, back=False):
        # H = [[1,1],[1,-1]] / sqrt(2). Undoing a previous mix exactly
        # divides each sum/difference by two and halves the squared denominator.
        a, b = self.amplitudes[:8], self.amplitudes[8:]
        raw = tuple((x + sign*u, y + sign*v)
                    for sign in (1, -1) for (x, y), (u, v) in zip(a, b))
        if back:
            if self.denominator_squared % 2 or any(x % 2 or y % 2 for x, y in raw):
                raise ValueError("no integral preimage in this layer")
            return Wave(tuple((x // 2, y // 2) for x, y in raw), self.denominator_squared // 2)
        return Wave(raw, self.denominator_squared * 2)

    def phase(self, q):
        return replace(self, amplitudes=self.amplitudes[:8] +
                       tuple(rotate(z, q) for z in self.amplitudes[8:]))

    def mark(self):
        return replace(self, amplitudes=self.amplitudes[:8] +
                       tuple(self.amplitudes[i ^ 1] for i in range(8, 16)))

    def visit(self, path, back=False):
        if path not in ("A", "B"):
            raise ValueError("unknown clock site")
        start = 0 if path == "A" else 8
        row = self.amplitudes[start:start + 8]
        k = 2 if back else -2
        shifted = row[k:] + row[:k]
        return replace(self, amplitudes=self.amplitudes[:start] + shifted +
                       self.amplitudes[start + 8:])

    def ports(self):
        return tuple(p for p in range(2)
                     if any(z != ZERO for z in self.amplitudes[8*p:8*p + 8]))

    def array(self):
        """For diagnostics only. No floating-point state participates in routing."""
        return np.array([complex(*z) for z in self.amplitudes]).reshape(SHAPE) / sqrt(self.denominator_squared)


def propagate(wave, ticks, quarters, marker, back=False):
    if back:
        wave = wave.mix(True).phase(-quarters)
        if marker == "erase":
            wave = wave.mark()
    else:
        wave = wave.mix()
        if marker != "clear":
            wave = wave.mark()
    for tick in ticks:
        wave = wave.visit(tick, back)
    if back:
        if marker != "clear":
            wave = wave.mark()
        return wave.mix(True)
    if marker == "erase":
        wave = wave.mark()
    return wave.phase(quarters).mix()


@dataclass(frozen=True)
class Packet:
    """Pulse, samples, control and optical registers. No saved old matching."""
    incoming: int | None
    outgoing: int | None
    pulses: tuple
    routes: Snapshot
    field: Wave

    @classmethod
    def from_cut(cls, state, wave):
        return cls(state.incoming, state.outgoing, state.pulses, state.routes, wave)

    def local(self, edges):
        return Cut(edges, self.incoming, self.outgoing, self.pulses, self.routes)


@dataclass(frozen=True)
class State:
    edges: tuple
    first: Packet
    second: Packet


class Feedback:
    def __init__(self, left, right, quarter, marker, connected):
        if (type(quarter) is not int or not 0 <= quarter < 4
                or marker not in ("mark", "clear", "erase") or type(connected) is not bool):
            raise ValueError("invalid analyzer setting")
        self.switch = Junction((left, right))
        self.settings = ((quarter, marker), (int(left != right), "clear"))
        self.connected = connected
        # Memoization shares computations of identical local subproblems across
        # the input census. The inverse has no reference to any forward trace.
        self.visit = lru_cache(maxsize=256)(self._visit)

    def start(self, orientation, control, source, second):
        a = self.switch.start(orientation, control, source)
        b = self.switch.start(orientation, 0, second)
        return State(a.edges, Packet.from_cut(a, Wave.source()), Packet.from_cut(b, Wave.source()))

    def _visit(self, index, edges, packet, back):
        if (packet.incoming is None) != back:
            raise ValueError("packet at the wrong endpoint")
        paths = self.switch.walks(packet.local(edges), back)
        result = None
        # Every order is checked against the entire field and the physical cut.
        for walk in paths:
            if walk.blocked:
                raise ValueError("unexpected capacity failure")
            wave = propagate(packet.field, walk.ticks, *self.settings[index], back)
            after = (walk.end.edges, Packet.from_cut(walk.end, wave))
            if result is not None and result != after:
                raise ValueError("order-dependent field")
            result = after
        return *result, tuple(w.ticks for w in paths)

    def _handoff(self, first, second):
        if first.outgoing is None or second.incoming is None:
            raise ValueError("feedback port not ready")
        ports = first.field.ports()
        if len(ports) != 1:
            return None
        # A port-1 wire toggles the next input slot. The first wave stays intact.
        return replace(second, incoming=second.incoming ^ (ports[0] if self.connected else 0))

    def run(self, initial):
        edges, one, paths = self.visit(0, initial.edges, initial.first, False)
        incoming = self._handoff(one, initial.second)
        if incoming is None:
            return State(edges, one, initial.second), (paths, ())
        edges, two, later = self.visit(1, edges, incoming, False)
        return State(edges, one, two), (paths, later)

    def reverse(self, state):
        edges = state.edges
        two = state.second
        later = ()
        if two.outgoing is not None:
            edges, two, later = self.visit(1, edges, two, True)
            two = self._handoff(state.first, two)
            if two is None:
                raise ValueError("lost the driving port")
        elif len(state.first.field.ports()) != 2:
            raise ValueError("unexplained missing second packet")
        edges, first, paths = self.visit(0, edges, state.first, True)
        return State(edges, first, two), (paths, later)
