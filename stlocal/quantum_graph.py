"""Physical graph part of M24. Port alternatives remain disjoint until inversion."""
from collections import Counter
from dataclasses import dataclass

from .causal_clock import Background
from .cut_memory import Audit, EVENT_LIMIT, Window, advance, retreat
from .cut_unitary import Layout, check_pair, motion
from .dyadic import Capacity


class Wide(Window):
    """A second, explicitly larger aperture for k=1. The readout still occurs at k=1."""
    @property
    def left(self):
        return -16

    @property
    def right(self):
        return 7


def sockets(events):
    return tuple(x for x in events if x in (-2, 1))


@dataclass(frozen=True)
class Travel:
    end: Background
    order: tuple
    alternate: tuple
    gray_sizes: tuple
    changed_arrows: int

    def shift(self):
        return motion(sockets(self.order))


def travel(start, window, guard):
    """Independently generate a forward motion, checking the local inverse immediately."""
    current, order = start, []
    gray = {sum(map(len, start.ring.lines))}
    central, arrows = 0, 0
    if guard:
        start.validate()
    for _ in range(EVENT_LIMIT):
        x = window.next_site(current, False)
        after = current.fire(x)
        if after.fire(x, back=True) != current:
            raise ValueError("the local graph inverse failed")
        if guard:
            after.validate()
        arrows += sum(a != b for a, b in zip(current.ring.black, after.ring.black, strict=True))
        gray.add(sum(map(len, after.ring.lines)))
        current = after
        order.append(x)
        central += int(x == 0)
        if central == window.k:
            break
    else:
        raise Capacity("one coherent branch exceeded the event limit")
    current.validate()
    evidence = Audit([])
    other, _ = advance(start, window, right=True, audit=evidence, guard=guard)
    if (other != current or Counter(order) != Counter(evidence.events)
            or motion(sockets(order)) != motion(sockets(evidence.events))):
        raise ValueError("scheduling changed a graph, local firing multiset or clock permutation")
    return Travel(current, tuple(order), tuple(evidence.events), tuple(sorted(gray)), arrows)


def undo(end, window, record, signal, guard=False):
    """Only terminal information. In particular there is no input or graph label argument."""
    first, second = Audit([]), Audit([])
    prior = end.active ^ bool(signal)
    late, _ = retreat(end, window, record, prior, audit=second, guard=guard)
    middle = late.toggle(signal)
    early, _ = retreat(middle, window, record, None, audit=first, guard=guard)
    start = early.particle()
    if window.encode(start, record) != 0:
        raise ValueError("record did not clear")
    return start, middle, tuple(first.events), tuple(second.events)


@dataclass(frozen=True)
class Path:
    travel: Travel
    back: tuple

    @property
    def shift(self):
        return self.travel.shift()

    @property
    def inverse(self):
        return motion(sockets(self.back), True)

    def check(self):
        if Counter(self.back) != Counter(self.travel.order):
            raise ValueError("reverse motion crossed a different set of events")
        check_pair(self.shift, self.inverse)

    def report(self, detailed=False):
        f = self.travel
        data = {"ticks": [f.order.count(-2), f.order.count(1)], "events": len(f.order),
                "extent": [min(f.order), max(f.order)], "gray_sizes": f.gray_sizes,
                "different_orders": f.order != f.alternate, "black_flips": f.changed_arrows,
                "socket_word": sockets(f.order), "alternate_sockets": sockets(f.alternate),
                "undo_sockets": sockets(self.back)}
        if detailed:
            data.update({"order": f.order, "alternate": f.alternate, "undo": self.back})
        return data


@dataclass(frozen=True)
class Circuit:
    register: int
    first: Path
    continuations: tuple[Path, Path]

    def layouts(self, connected):
        if type(connected) is not bool:
            raise ValueError("wire must be present or absent")
        paths = self.continuations if connected else (self.continuations[0],)*2
        active = tuple(x.travel.end.active for x in paths)
        return (Layout(self.first.shift, tuple(x.shift for x in paths), active),
                Layout(self.first.inverse, tuple(x.inverse for x in paths), active))


def compile_cut(start, window, guard=False):
    """A branch for either first output port. Both must close, even for a dark port."""
    record = window.encode(start)
    armed = start.particle()
    if armed.particle() != start:
        raise ValueError("carrier arming failed its inverse")
    initial = travel(armed, window, guard)
    first, legs = None, []
    for signal in (0, 1):
        switched = initial.end.toggle(signal)
        if switched.toggle(signal) != initial.end:
            raise ValueError("signal edit failed its inverse")
        leg = travel(switched, window, guard)
        recovered, middle, reverse1, reverse2 = undo(leg.end, window, record, signal, guard)
        if recovered != start or middle != initial.end:
            raise ValueError("independent graph inverse failed")
        if first is None:
            first = Path(initial, reverse1)
            first.check()
        elif first.back != reverse1:
            raise ValueError("restoration of packet one depended on the later port")
        part = Path(leg, reverse2)
        part.check()
        legs.append(part)
    return Circuit(record, first, tuple(legs))


class Images:
    """Intern physical endpoints by equality. The inverse lookup is an external proof."""
    def __init__(self):
        self.graphs = {}
        self.origins = set()
        self.reverse = ({}, {})
        self.entries = {}

    def insert(self, start, circuit):
        if start in self.origins:
            raise ValueError("duplicate graph entry")
        if len(circuit.continuations) != 2:
            raise ValueError("incomplete graph images")
        for s, path in enumerate(circuit.continuations):
            world = path.travel.end
            if (self.graphs.get(world), circuit.register) in self.reverse[s]:
                raise ValueError("physical images collided at a fixed control")
        index = len(self.origins)
        self.origins.add(start)
        encoded = []
        for s, path in enumerate(circuit.continuations):
            world = path.travel.end
            label = self.graphs.setdefault(world, len(self.graphs))
            key = label, circuit.register
            self.reverse[s][key] = index
            encoded.append(key)
        self.entries[index] = tuple(encoded)
        return index

    def image(self, index, first_code, link):
        return self.entries[index][(first_code >> 3) if link else 0]

    def check(self):
        size = len(self.origins)
        if size == 0 or any(len(m) != size for m in self.reverse):
            raise ValueError("missing graph image")
        for i in range(size):
            for s, pair in enumerate(self.entries[i]):
                if self.reverse[s].get(pair) != i:
                    raise ValueError("ambiguous physical indexing")
        return {"inputs": size, "terminal_graphs": len(self.graphs),
                "images_per_control": [len(m) for m in self.reverse],
                "different_bare_images": [len({g for g, _ in m}) for m in self.reverse]}
