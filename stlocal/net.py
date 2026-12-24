"""One token per wire. A token is a bit on a particular edge, never a trace."""
from collections import deque
from dataclasses import dataclass
import random

import networkx as nx

from .logic import Gate, check_bits
from .protocol import protocol

_DEFAULT = protocol()
LIMIT = _DEFAULT["limits"]


class Cutoff(RuntimeError):
    """A budget was exhausted. This is not a divergence result."""


@dataclass(frozen=True, slots=True)
class Cut:
    bits: tuple[int, ...]
    edges: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class Execution:
    final: Cut
    order: tuple[int, ...]
    readable: int


class Net:
    """Compile a word into its per-wire partial order, with no data present."""

    def __init__(self, width: int, gates):
        if type(width) is not int or width <= 0:
            raise ValueError("invalid width")
        self.width = width
        self.gates = tuple(gates)
        graph = nx.MultiDiGraph()
        graph.add_nodes_from(range(len(self.gates)))
        wires = [[] for _ in range(width)]
        slots = []
        depths = []
        for event, gate in enumerate(self.gates):
            if type(gate) is not Gate or max(gate.ports) >= width:
                raise ValueError("wire out of range or invalid gate")
            slots.append(tuple(len(wires[p]) for p in gate.ports))
            for port, wire in enumerate(gate.ports):
                path = wires[wire]
                if path:
                    parent = path[-1]
                    graph.add_edge(parent, event, key=wire, wire=wire,
                                   src=self.gates[parent].ports.index(wire), dst=port)
                path.append(event)
            depths.append(1 + max((depths[i] for i in graph.predecessors(event)), default=0))
        self.dag = nx.freeze(graph)
        self.paths = tuple(map(tuple, wires))
        self.slots = tuple(slots)
        self.ends = tuple(map(len, self.paths))
        self.depth = max(depths, default=0)

    def load(self, bits: tuple[int, ...]) -> Cut:
        check_bits(bits, self.width)
        return Cut(bits, (0,) * self.width)

    def validate(self, cut, backward=False):
        """Offline check that a supplied cut is a down-set of the event graph."""
        if type(backward) is not bool:
            raise ValueError("direction must be boolean")
        check_bits(cut.bits, self.width)
        positions = cut.edges
        if (type(positions) is not tuple or len(positions) != self.width
                or any(type(i) is not int or not 0 <= i <= n
                       for i, n in zip(positions, self.ends))):
            raise ValueError("invalid cut edge")
        for gate, slots in zip(self.gates, self.slots):
            if len({positions[w] > i for w, i in zip(gate.ports, slots)}) != 1:
                raise ValueError("cut splits an event")

    def _enabled(self, edges, event, backward):
        for w, s in zip(self.gates[event].ports, self.slots[event]):
            if edges[w] != s + backward:
                return False
        return True

    def enabled(self, cut, backward=False):
        self.validate(cut, backward)
        return tuple(i for i in range(len(self.gates))
                     if self._enabled(cut.edges, i, backward))

    def _fire(self, bits, edges, event, backward):
        if (type(event) is not int or not 0 <= event < len(self.gates)
                or not self._enabled(edges, event, backward)):
            raise ValueError("event is not locally enabled")
        gate = self.gates[event]
        gate.apply(bits)
        delta = -1 if backward else 1
        for w in gate.ports:
            edges[w] += delta

    def step(self, cut, event, backward=False):
        """A checked public step. The global cut check is an audit outside the rule."""
        self.validate(cut, backward)
        bits, edges = list(cut.bits), list(cut.edges)
        self._fire(bits, edges, event, backward)
        return Cut(tuple(bits), tuple(edges))

    def observe(self, cut, outputs):
        """Read a named set of output ports only when all are locally final."""
        self.validate(cut)
        self._outputs(outputs)
        if any(cut.edges[w] != self.ends[w] for w in outputs):
            return None
        return tuple(cut.bits[w] for w in outputs)

    def _outputs(self, outputs):
        if (type(outputs) is not tuple
                or any(type(w) is not int or not 0 <= w < self.width for w in outputs)
                or len(set(outputs)) != len(outputs)):
            raise ValueError("bad output boundary")

    def run(self, cut, policy="fifo", *, backward=False, outputs=None, limit=LIMIT["events"]):
        self.validate(cut, backward)
        if policy not in _DEFAULT["schedules"] or type(limit) is not int or limit < 0:
            raise ValueError("bad scheduler or budget")
        if outputs is None:
            outputs = tuple(range(self.width))
        self._outputs(outputs)
        goal = (0,) * self.width if backward else self.ends
        bits, edges = list(cut.bits), list(cut.edges)
        ready = deque(i for i in range(len(self.gates)) if self._enabled(edges, i, backward))
        order = []
        # The observer never participates in selecting events.
        remaining = {w for w in outputs if edges[w] != goal[w]}
        first = 0 if not remaining else None
        rng = random.Random(17) if policy == "seed17" else None
        while ready:
            if len(order) >= limit:
                raise Cutoff(f"event budget {limit}")
            if rng is not None:
                index = rng.randrange(len(ready))
                event = ready[index]
                del ready[index]
            else:
                event = ready.popleft() if policy == "fifo" else ready.pop()
            self._fire(bits, edges, event, backward)
            order.append(event)
            affected = set()
            for w in self.gates[event].ports:
                if edges[w] == goal[w]:
                    remaining.discard(w)
                else:
                    affected.add(self.paths[w][edges[w] - backward])
            if first is None and not remaining:
                first = len(order)
            for other in sorted(affected):
                if self._enabled(edges, other, backward):
                    ready.append(other)
        if tuple(edges) != goal or first is None:
            raise ValueError("stuck graph")
        return Execution(Cut(tuple(bits), tuple(edges)), tuple(order), first)

    def replay(self, initial, order, backward=False):
        self.validate(initial, backward)
        bits, edges = list(initial.bits), list(initial.edges)
        for event in order:
            self._fire(bits, edges, event, backward)
        if tuple(edges) != ((0,) * self.width if backward else self.ends):
            raise ValueError("incomplete trace")
        return Cut(tuple(bits), tuple(edges))

    def explore(self, start, expected, *, backward=False, states=LIMIT["states"],
                transitions=LIMIT["transitions"]):
        """Merge cuts by physical token positions and check bits at every shared cut."""
        self.validate(start)
        self.validate(expected)
        if any(type(n) is not int or n < 0 for n in (states, transitions)):
            raise ValueError("invalid budgets")
        if states == 0:
            raise Cutoff("state budget")
        queue = deque([start])
        seen = {start.edges: start.bits}
        paths = {start.edges: 1}
        attempts = terminals = order_count = 0
        while queue:
            cut = queue.popleft()
            choices = self.enabled(cut, backward)
            if not choices:
                if cut != expected:
                    raise ValueError("wrong complete terminal")
                terminals += 1
                order_count += paths[cut.edges]
            for i in choices:
                if attempts == transitions:
                    raise Cutoff("transition budget")
                nxt = self.step(cut, i, backward)
                if self.step(nxt, i, not backward) != cut:
                    raise ValueError("failed local inverse")
                attempts += 1
                if nxt.edges not in seen:
                    if len(seen) == states:
                        raise Cutoff("state budget")
                    seen[nxt.edges] = nxt.bits
                    queue.append(nxt)
                if seen[nxt.edges] != nxt.bits:
                    raise ValueError("inconsistent shared cut")
                # Each path to this cut has the same length (one gate per edge of the search).
                paths[nxt.edges] = paths.get(nxt.edges, 0) + paths[cut.edges]
        return {"states": len(seen), "transitions": attempts,
                "terminals": terminals, "orders": order_count}
