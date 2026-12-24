"""Finite multi-record execution on one fixed port graph with per-lane cursors."""
from collections import deque
from dataclasses import dataclass
import random

from .logic import Gate, check_bits
from .net import Cutoff, LIMIT


@dataclass(frozen=True)
class State:
    data: tuple[int, ...]
    cursor: tuple[int, ...]


class Resident:
    """Each external lane is a finite tape. Each internal lane is a single bit.

    A cursor points to an edge in that lane's cyclic gate list and a tape slot.
    Crossing a return edge advances that lane only. The local guards never need
    a program counter, a task barrier, or any information from an execution log.
    """

    def __init__(self, program, count):
        if type(count) is not int or count < 1:
            raise ValueError("expected a positive number of records")
        self.program, self.count = program, count
        self.net = program.net()
        self.ng = len(program.gates)
        self.span = tuple(h + 1 for h in self.net.ends)
        self.ends = tuple(count * d for d in self.span)
        self.io = program.inputs + program.output_count
        self.size = program.scratch + count * self.io
        # Reuse the same gate table and the very same scratch cells on each crossing.
        self.ops = tuple(Gate(g.kind, tuple(range(len(g.ports))), g.exchange)
                         for g in program.gates)

    def load(self, inputs):
        if len(inputs) != self.count:
            raise ValueError("wrong stream length")
        data = [0] * self.program.scratch
        for x in inputs:
            check_bits(x, self.program.inputs)
            data.extend(x + (0,) * self.program.output_count)
        return State(tuple(data), (0,) * self.program.width)

    def _address(self, lane, row):
        p = self.program
        if p.inputs <= lane < p.inputs + p.scratch:
            return lane - p.inputs
        return p.scratch + self.io * row + (lane if lane < p.inputs else lane - p.scratch)

    def _choice(self, pos, lane, inverse):
        step = pos[lane] - int(inverse)
        if not 0 <= step < self.ends[lane]:
            return None
        row, s = divmod(step, self.span[lane])
        if s == self.net.ends[lane]:
            return row, self.ng + lane
        event = self.net.paths[lane][s]
        gate = self.program.gates[event]
        # Only this gate's ordered ports may be examined.
        for w, slot in zip(gate.ports, self.net.slots[event]):
            if pos[w] != row * self.span[w] + slot + int(inverse):
                return None
        return row, event

    def _lanes(self, event):
        return self.program.gates[event].ports if event < self.ng else (event - self.ng,)

    def _apply(self, data, pos, key, inverse):
        row, event = key
        if (type(row) is not int or type(event) is not int
                or not 0 <= event < self.ng + self.program.width):
            raise ValueError("invalid event")
        lanes = self._lanes(event)
        if self._choice(pos, lanes[0], inverse) != key:
            raise ValueError("out-of-order local move")
        if event < self.ng:
            cells = tuple(self._address(w, row) for w in lanes)
            values = [data[i] for i in cells]
            self.ops[event].apply(values)
            for i, bit in zip(cells, values):
                data[i] = bit
        for i in lanes:
            pos[i] += -1 if inverse else 1
        return lanes

    def _check_source(self, state, inverse):
        if type(inverse) is not bool:
            raise ValueError("direction must be boolean")
        check_bits(state.data, self.size)
        check = self.ends if inverse else (0,) * self.program.width
        if (type(state.cursor) is not tuple or state.cursor != check
                or any(type(x) is not int for x in state.cursor)):
            raise ValueError("expected complete endpoint")

    def run(self, state, policy, inverse=False, *, limit=LIMIT["events"]):
        self._check_source(state, inverse)
        if policy not in ("fifo", "lifo", "seed17") or type(limit) is not int or limit < 0:
            raise ValueError("invalid policy or event budget")
        pos, data = list(state.cursor), list(state.data)
        queue, pending, trace = deque(), set(), []
        clean = []
        rng = random.Random(17)
        available = [[False] * self.program.output_count for _ in range(self.count)]
        ready_at = [None] * self.count
        stamps = [0] * self.program.width

        def refresh(lanes):
            for w in lanes:
                key = self._choice(pos, w, inverse)
                if key is not None and key not in pending:
                    queue.append(key)
                    pending.add(key)

        refresh(range(self.program.width))
        while queue:
            if len(trace) >= limit:
                raise Cutoff("stream event budget")
            i = rng.randrange(len(queue)) if policy == "seed17" else (0 if policy == "fifo" else -1)
            key = queue[i]
            del queue[i]
            pending.remove(key)
            row, event = key
            lanes = self._apply(data, pos, key, inverse)
            trace.append(key)
            depth = 1 + max(stamps[w] for w in lanes)
            for w in lanes:
                stamps[w] = depth
            if not inverse and event >= self.ng:
                w = event - self.ng
                if w in self.program.outputs:
                    available[row][w - self.program.outputs[0]] = True
                    if all(available[row]):
                        ready_at[row] = len(trace)
                elif w >= self.program.inputs:
                    # This is a passive audit at the return port, never a reset.
                    if data[self._address(w, row)] != 0:
                        raise ValueError("dirty work bit at reuse")
                    clean.append((row, w))
            refresh(lanes)
        target = (0,) * self.program.width if inverse else self.ends
        if tuple(pos) != target or len(trace) != self.count * (self.program.width + self.ng):
            raise ValueError("incomplete resident run")
        if not inverse and (len(clean) != self.program.scratch * self.count or None in ready_at):
            raise ValueError("missing boundary observation")
        return State(tuple(data), tuple(pos)), trace, {
            "readout": ready_at, "depth": max(stamps), "clean_returns": len(clean)}

    def replay(self, initial, trace, inverse=False):
        self._check_source(initial, inverse)
        pos, data = list(initial.cursor), list(initial.data)
        for key in trace:
            self._apply(data, pos, tuple(key), inverse)
        if tuple(pos) != ((0,) * self.program.width if inverse else self.ends):
            raise ValueError("incomplete replay")
        return State(tuple(data), tuple(pos))

    def outputs(self, end):
        self._check_source(end, True)
        return tuple(tuple(end.data[self._address(w, i)] for w in self.program.outputs)
                     for i in range(self.count))

    def resources(self):
        return {"gate_sites": self.ng, "lane_count": self.program.width,
                "data_bits": self.size, "scratch_bits": self.program.scratch,
                "cursor_bits": sum(n.bit_length() for n in self.ends),
                "boundary_moves": self.count * self.program.width,
                "gate_events": self.count * self.ng}
