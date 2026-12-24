"""One meeting with an explicit two-by-two matching at the entrance.

A pulse's label travels with the pulse. Later tick sites do not query the
entrance. Logical labels are rejoined only on the reverse entrance move.
"""
from dataclasses import dataclass, replace
from itertools import product

from .geometry import Router, Snapshot, CapacityError, paths_for
from .logic import bit_rows, check_bits
from .net import Cutoff, LIMIT

RAILS = ("L", "R")


@dataclass(frozen=True)
class Cut:
    edges: tuple
    incoming: int | None
    outgoing: int | None
    pulses: tuple
    routes: Snapshot


@dataclass(frozen=True)
class Walk:
    events: tuple
    ticks: str
    end: Cut
    blocked: bool = False


def match(labels, swapped):
    return tuple(zip(labels, RAILS[::-1] if swapped else RAILS))


def rewire(edges, control):
    """An involution on two occupied port matches. No old-edge history."""
    check_bits((control,), 1)
    (a, left), (b, right) = edges
    if {a, b} != {"A", "B"} or {left, right} != set(RAILS):
        raise ValueError("not a matching")
    return ((a, right), (b, left)) if control else edges


class Junction:
    def __init__(self, lengths=(2, 1), *, coupled=True, capacity=1, labels=("A", "B")):
        if labels not in (("A", "B"), ("B", "A")) or type(coupled) is not bool:
            raise ValueError("invalid pulse labels or coupling")
        self.labels = labels
        self.coupled = coupled
        self.router = Router(paths_for(*lengths), capacity=capacity)
        self.lengths = lengths

    def start(self, orientation, control, samples):
        check_bits((orientation, control), 2)
        check_bits(samples, sum(self.lengths))
        k = self.lengths[0]
        routes = self.router.start(((samples[:k], samples[k:]),))
        return Cut(match(self.labels, orientation), control, None, self.labels, routes)

    def enabled(self, cut, back=False):
        if type(back) is not bool:
            raise ValueError("direction must be Boolean")
        if cut.incoming is not None:
            return () if back else ("switch",)
        ops = self.router.enabled(cut.routes, back)
        if back and not ops and self._at_entrance(cut.routes):
            return ("switch",)
        return tuple(RAILS["AB".index(o)] if o in ("A", "B") else o for o in ops)

    def _at_entrance(self, routes):
        return not routes.buffers and all(
            lane.at == path[0] and not lane.cargo and not lane.delivered
            for lane, path in zip(routes.lanes, self.router.paths, strict=True))

    def _switch(self, cut, back):
        if not self._at_entrance(cut.routes):
            raise ValueError("entrance occupied")
        control = cut.outgoing if back else cut.incoming
        edges = rewire(cut.edges, control if self.coupled else 0)
        if back:
            # Follow the actual current matching towards the two input ports.
            incoming = {label: cut.pulses[RAILS.index(rail)] for label, rail in cut.edges}
            pulses = tuple(incoming[name] for name in self.labels)
            return Cut(edges, control, None, pulses, cut.routes)
        arriving = dict(zip(self.labels, cut.pulses, strict=True))
        output = {rail: arriving[name] for name, rail in edges}
        return Cut(edges, None, control, tuple(output[r] for r in RAILS), cut.routes)

    def step(self, cut, op, back=False):
        """Return the new cut and the local pulse label, or '' for a non-tick."""
        if op not in self.enabled(cut, back):
            raise ValueError("event not enabled")
        if op == "switch":
            return self._switch(cut, back), ""
        index = RAILS.index(op) if op in RAILS else None
        event = "AB"[index] if index is not None else op
        routes = self.router.step(cut.routes, event, back)
        return replace(cut, routes=routes), cut.pulses[index] if index is not None else ""

    def walks(self, start, back=False, limits=None):
        """Explore every order, including both sides of each commuting square."""
        limits = LIMIT if limits is None else limits
        pending = [Walk((), "", start)]
        seen, finished = {}, []
        transitions = 0
        while pending:
            walk = pending.pop()
            cut = walk.end
            position = (cut.incoming is None, bool(cut.routes.buffers),
                        tuple((v.at, len(v.delivered)) for v in cut.routes.lanes))
            signature = cut, tuple(sorted(walk.ticks))
            if signature != seen.setdefault(position, signature):
                raise ValueError("conflicting data on a shared frontier")
            if len(seen) > limits["states"]:
                raise Cutoff("junction states")
            enabled = self.enabled(cut, back)
            if not enabled:
                finished.append(walk)
            for op in enabled:
                transitions += 1
                if transitions > limits["transitions"]:
                    raise Cutoff("junction transitions")
                try:
                    nxt, tick = self.step(cut, op, back)
                except CapacityError:
                    if back or op != "pack":
                        raise
                    finished.append(replace(walk, blocked=True))
                    continue
                if self.step(nxt, op, not back) != (cut, tick):
                    raise ValueError("local inverse failed")
                pending.append(Walk(walk.events + (op,), walk.ticks + tick, nxt))
        if len({(w.end, w.blocked) for w in finished}) != 1:
            raise ValueError("nonunique terminal cut")
        return finished


def initial_cases(machine):
    return product((0, 1), (0, 1), bit_rows(sum(machine.lengths)))
