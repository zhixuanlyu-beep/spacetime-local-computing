"""A finite two-route clock and reversible one-slot buffers.

The routing graph is a classical control. Independent clocks do not consult each
other. Only a physical meeting of the two pulses allows a local packet exchange.
"""
from dataclasses import dataclass, replace
from collections import deque
import random

import networkx as nx

from .logic import check_bits
from .net import Cutoff, LIMIT


class CapacityError(RuntimeError):
    """The required lossless local rewrite does not fit the declared capacity."""


@dataclass(frozen=True)
class Packet:
    # Boundary names are local to the arm. Spill is encoded by subdivision.
    head: int
    edges: tuple[tuple[str, str], ...]


DIRECT = (("base", "out"),)
SPLIT = (("base", "base.r"), ("base.r", "out"))


def pack(cargo, capacity=1):
    if len(cargo) not in (1, 2) or type(capacity) is not int or capacity not in (0, 1):
        raise ValueError("bad packet or capacity")
    check_bits(cargo, len(cargo))
    spill = len(cargo) == 2 and cargo[1] == 1
    if spill and not capacity:
        raise CapacityError("one occupied extra slot needed")
    return Packet(cargo[0], SPLIT if spill else DIRECT)


def unpack(packet, width):
    if (type(width) is not int or width not in (1, 2)
            or packet.edges not in (DIRECT, SPLIT)
            or (width == 1 and packet.edges == SPLIT)):
        raise ValueError("incompatible packet topology")
    check_bits((packet.head,), 1)
    return (packet.head,) if width == 1 else (packet.head, int(packet.edges == SPLIT))


@dataclass(frozen=True)
class Lane:
    at: str                 # Next site, or port J of the local junction
    clock: int              # The only internal clock variable, modulo four
    samples: tuple          # Finite input tapes, one per physical site
    cargo: tuple = ()
    delivered: tuple = ()


@dataclass(frozen=True)
class Snapshot:
    lanes: tuple[Lane, Lane]
    buffers: tuple[Packet, ...] = ()


class Router:
    def __init__(self, paths, capacity=1):
        if (type(paths) is not tuple or len(paths) != 2 or type(capacity) is not int
                or capacity not in (0, 1)):
            raise ValueError("two paths and a finite buffer required")
        self.paths = paths
        self.capacity = capacity
        self.successor, self.predecessor, self.memory = [], [], []
        graph = nx.DiGraph()
        for i, names in enumerate(paths):
            if (type(names) is not tuple or len(names) not in (1, 2)
                    or any(type(x) is not str or not x or x in ("J", "S") for x in names)
                    or len(set(names)) != len(names)):
                raise ValueError("path must visit one or two distinct tick sites")
            connections = dict(zip(names, names[1:] + ("J",)))
            self.successor.append(connections)
            self.predecessor.append({end: site for site, end in connections.items()})
            self.memory.append({name: j for j, name in enumerate(names)})
            graph.add_edge("S", (i, names[0]))
            for a, b in connections.items():
                graph.add_edge((i, a), "J" if b == "J" else (i, b))
        self.graph = nx.freeze(graph)

    def start(self, frames):
        """Frame i carries one independently supplied sample for each tick site."""
        if not frames or any(len(row) != 2 for row in frames):
            raise ValueError("one or more two-arm input frames required")
        lanes = []
        for i, names in enumerate(self.paths):
            for row in frames:
                check_bits(row[i], len(names))
            tapes = tuple(tuple(row[i][j] for row in frames) for j in range(len(names)))
            lanes.append(Lane(names[0], 0, tapes))
        return Snapshot(tuple(lanes))

    def enabled(self, s, backward=False):
        if type(backward) is not bool:
            raise ValueError("direction must be boolean")
        if s.buffers:
            return ("pack",) if backward else ("release",)
        if backward:
            if all(lane.at == path[0] and lane.delivered
                   for path, lane in zip(self.paths, s.lanes)):
                return ("release",)
            return tuple("AB"[i] for i, lane in enumerate(s.lanes)
                         if lane.at in self.predecessor[i] and lane.cargo)
        if all(lane.at == "J" for lane in s.lanes):
            return ("pack",)
        return tuple("AB"[i] for i, lane in enumerate(s.lanes)
                     if lane.at != "J" and lane.samples[self.memory[i][lane.at]])

    def _move(self, lane, i, backward):
        # The tick rule accesses just the current edge, pulse and local stream.
        site = self.predecessor[i][lane.at] if backward else lane.at
        slot = self.memory[i][site]
        tapes = list(lane.samples)
        if backward:
            tapes[slot] = (lane.cargo[-1],) + tapes[slot]
            return replace(lane, at=site, samples=tuple(tapes), cargo=lane.cargo[:-1],
                           clock=(lane.clock - 1) % 4)
        bit, tapes[slot] = tapes[slot][0], tapes[slot][1:]
        return replace(lane, at=self.successor[i][site], samples=tuple(tapes),
                       cargo=lane.cargo + (bit,), clock=(lane.clock + 1) % 4)

    def step(self, s, event, backward=False):
        if event not in self.enabled(s, backward):
            raise ValueError("unavailable site or junction")
        if event in ("A", "B"):
            i = int(event == "B")
            lanes = list(s.lanes)
            lanes[i] = self._move(lanes[i], i, backward)
            return Snapshot(tuple(lanes))
        if event == "pack" and not backward:
            return Snapshot(tuple(replace(lane, cargo=()) for lane in s.lanes),
                            tuple(pack(lane.cargo, self.capacity) for lane in s.lanes))
        if event == "release" and backward:
            return Snapshot(tuple(replace(lane, at="J", delivered=lane.delivered[:-1])
                                  for lane in s.lanes),
                            tuple(pack(lane.delivered[-1], self.capacity) for lane in s.lanes))
        # Both unpack operations follow the current packet edges. No saved cargo.
        updated = []
        for lane, packet, path in zip(s.lanes, s.buffers, self.paths, strict=True):
            value = unpack(packet, len(path))
            if backward:
                updated.append(replace(lane, cargo=value))
            else:
                updated.append(replace(lane, at=path[0], delivered=lane.delivered + (value,)))
        return Snapshot(tuple(updated))

    def run(self, start, policy, backward=False, limit=LIMIT["events"]):
        if policy not in ("fifo", "lifo", "seed17") or type(limit) is not int or limit < 0:
            raise ValueError("invalid policy or event budget")
        rng = random.Random(17)
        s = start
        trace, pending = [], []
        while allowed := self.enabled(s, backward):
            pending.extend(t for t in allowed if t not in pending)
            if len(trace) >= limit:
                raise Cutoff("routing event budget")
            j = rng.randrange(len(pending)) if policy == "seed17" else (0 if policy == "fifo" else -1)
            event = pending.pop(j)
            site = None
            if event in ("A", "B"):
                i = int(event == "B")
                site = s.lanes[i].at
                if backward:
                    site = self.predecessor[i][site]
            s = self.step(s, event, backward)
            trace.append({"event": event, "site": site, "clocks": [a.clock for a in s.lanes],
                          "links": [packet.edges for packet in s.buffers]})
        return s, trace

    def explore(self, start, expected, backward=False):
        """Every edge gets a local inverse check. Compare entire shared snapshots."""
        def location(s):
            return (bool(s.buffers), tuple((a.at, len(a.delivered)) for a in s.lanes))
        origin = location(start)
        snapshots = {origin: start}
        paths = {origin: 1}
        pending = deque([origin])
        attempts = terminals = orders = 0
        while pending:
            where = pending.popleft()
            src = snapshots[where]
            choices = self.enabled(src, backward)
            if not choices:
                if src != expected:
                    raise ValueError("wrong routed result")
                orders += paths[where]
                terminals += 1
            for event in choices:
                if attempts >= LIMIT["transitions"]:
                    raise Cutoff("routing transitions")
                nxt = self.step(src, event, backward)
                if self.step(nxt, event, not backward) != src:
                    raise ValueError("route does not invert")
                attempts += 1
                loc = location(nxt)
                if loc not in snapshots:
                    if len(snapshots) >= LIMIT["states"]:
                        raise Cutoff("routing states")
                    pending.append(loc)
                    snapshots[loc] = nxt
                if snapshots[loc] != nxt:
                    raise ValueError("inconsistent meeting history")
                paths[loc] = paths.get(loc, 0) + paths[where]
        return {"states": len(snapshots), "transitions": attempts,
                "terminals": terminals, "orders": orders}


def paths_for(a, b):
    if any(type(n) is not int or n not in (1, 2) for n in (a, b)):
        raise ValueError("length outside finite routing family")
    return tuple(tuple(f"site{j}" for j in range(n)) for n in (a, b))
