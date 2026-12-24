"""An instrumented, single-bar extension of the M11 uniform transcription.

A probe follows the ancestors of a return at site 0. Only local firings at
the two clock sockets act on its field. Tags and observations never govern
which graph rewrite is physically allowed.
"""
from dataclasses import dataclass, replace

from .dilation import Ring, Site, Unready, advance, bits, validate_ports
from .dyadic import Atom, Capacity, canonical_chain, shift
from .feedback import Wave

COUNTER_BITS = 3


@dataclass(frozen=True)
class Background:
    ring: Ring
    active: bool

    @property
    def radius(self):
        return len(self.ring.cells)//2

    def edges(self):
        for edge in self.ring.edges():
            if self.active or edge[0][1] != "d":
                yield edge

    def validate(self):
        if self.active:
            self.ring.validate()
        else:
            if self.ring.bridge != 1:
                raise ValueError("dormant bridge holds a hidden direction")
            for row in self.ring.lines:
                if canonical_chain(bits(row)) != bits(row):
                    raise ValueError("noncanonical gray chain")
            validate_ports(self.ring.sites(), self.edges())
        return self

    def toggle(self, signal):
        """Local addition/removal of both d edges at a matching, ready socket."""
        b = self.ring.black
        if (b[-2], b[-1], b[0], self.ring.bridge) != (1, 1, -1, 1):
            raise Unready("switch is not at a return cut")
        if type(signal) is not int or signal not in (0, 1):
            raise ValueError("bad control wire")
        return Background(self.ring, self.active ^ bool(signal))

    def particle(self):
        return self.toggle(self.ring.cells[0].bits & 1)

    def address(self, x):
        r = self.radius
        return (x+r) % (2*r+1) - r

    def inputs(self, x):
        """Black dependencies plus the long d edge. Gray paths parallel black edges."""
        g = self.ring
        n = len(g.cells)
        if g.black[(x-1) % n] == 1:
            yield self.address(x-1)
        if g.black[x] == -1:
            yield self.address(x+1)
        if self.active:
            if x == 0 and g.bridge == 1:
                yield -2
            if x == -2 and g.bridge == -1:
                yield 0

    def enabled(self, x, back=False):
        if self.active:
            try:
                self.ring.cone(x, back)
            except Unready:
                return False
            return True
        sign = -1 if back else 1
        return self.ring.black[x-1] == -sign and self.ring.black[x] == sign

    def fire(self, x, back=False, limit=16):
        if self.active:
            return Background(self.ring.step(x, "uniform", backward=back, limit=limit), True)
        if not self.enabled(x, back):
            raise Unready("ordinary site is not ready")
        # Fig. 3(a) without optional dilation edges.
        g = self.ring
        u, v = self.address(x-1), self.address(x+1)
        cells, black, lines = list(g.cells), list(g.black), list(g.lines)
        sign = -1 if back else 1
        left, center, right = cells[u], cells[x], cells[v]
        cells[u] = Site(left.name, (left.bits & 2) | (center.bits & 1))
        cells[x] = Site(shift(center.name, sign), (right.bits & 2) | (left.bits & 1))
        cells[v] = Site(right.name, (center.bits & 2) | (right.bits & 1))
        lines[u], lines[x] = advance(lines[x], sign), advance(lines[u], sign)
        black[u] *= -1
        black[x] *= -1
        return Background(Ring(tuple(cells), tuple(black), 1, tuple(lines)), False)

    def prerequisite(self, right_first=False):
        """Request one available ancestor. No per-site firing quotas."""
        pending, expanded = [0], set()
        while pending:
            x = pending.pop()
            if x in expanded:
                continue
            expanded.add(x)
            if self.enabled(x):
                return x
            pending.extend(sorted(self.inputs(x), reverse=not right_first))
        raise Unready("return blocked in the requested cone")


def background(radius, local, gray=(), reverse_seam=False):
    if (type(radius) is not int or radius < 3 or len(local) != 4
            or canonical_chain(gray) != gray):
        raise ValueError("bad input cut")
    size = 2*radius+1
    cells, black, lines = [None]*size, [0]*size, [()]*size
    for i in range(-radius, radius+1):
        name = Atom(2*abs(i) + int(i < 0))
        b = local[i+2] if -2 <= i <= 1 else int(i in (-3, -5))
        cells[i] = Site(name, b)
        black[i] = 1 if (i == -1 or i < -1 and i % 2 == 0 or i > 0 and i % 2) else -1
    black[radius] = 1 if reverse_seam else -1
    lines[1] = tuple(Site(Atom(1000+j), b) for j, b in enumerate(gray))
    return Background(Ring(tuple(cells), tuple(black), 1, tuple(lines)), False).validate()


def impulse(field, site, back=False, swapped=False):
    if site not in (-2, 1):
        return field
    label = "B" if (site == 1) ^ swapped else "A"
    return field.visit(label, back)


@dataclass(frozen=True)
class Packet:
    field: Wave
    counters: tuple

    def ticks(self):
        return self.counters[-2], self.counters[1]

    def port(self):
        ports = self.field.ports()
        if len(ports) != 1:
            raise Unready("not a classical output")
        return ports[0]


def expose(world, field, *, right_first=False, swapped=False, guard=False):
    """Stop on the second local return. The event list is external evidence only."""
    count = [0]*len(world.ring.cells)
    events = []
    while count[0] < 2:
        x = world.prerequisite(right_first)
        if count[x]+1 >= 1 << COUNTER_BITS:
            raise Capacity("local counter overflow")
        world = world.fire(x)
        if guard:
            world.validate()
        field = impulse(field, x, swapped=swapped)
        count[x] += 1
        events.append(x)
    return world, Packet(field, tuple(count)), tuple(events)


def rewind(world, packet, *, right_first=True, swapped=False):
    """Select enabled future sites with unconsumed counters, never an event log."""
    field, count = packet.field, list(packet.counters)
    if len(count) != len(world.ring.cells) or any(type(n) is not int or not 0 <= n < 8 for n in count):
        raise ValueError("invalid counter frame")
    r = world.radius
    order = range(r, -r-1, -1) if right_first else range(-r, r+1)
    remaining = {x for x in order if count[x]}
    while remaining:
        for x in order:
            if x in remaining and world.enabled(x, True):
                world = world.fire(x, back=True)
                field = impulse(field, x, True, swapped)
                count[x] -= 1
                if not count[x]:
                    remaining.remove(x)
                break
        else:
            raise Unready("cannot reverse the instrumented cut")
    return world, field


def analyze(packet, quarter, back=False):
    field = packet.field
    result = field.mix(True).phase(-quarter) if back else field.phase(quarter).mix()
    return replace(packet, field=result)


@dataclass(frozen=True)
class Terminal:
    world: Background
    first: Packet
    second: Packet


def forward(start, quarter, connected, right_first=False, guard=False):
    world = start.particle()
    wave = Wave.source().mix()
    world, a, one = expose(world, wave, right_first=right_first, guard=guard)
    a = analyze(a, quarter)
    world = world.toggle(a.port() if connected else 0)
    world, b, two = expose(world, wave, right_first=right_first, guard=guard)
    return Terminal(world, a, analyze(b, 0)), (one, two)


def backward(end, quarter, connected, right_first=True):
    world, second = rewind(end.world, analyze(end.second, 0, True), right_first=right_first)
    world = world.toggle(end.first.port() if connected else 0)
    world, first = rewind(world, analyze(end.first, quarter, True), right_first=right_first)
    if first.mix(True) != Wave.source() or second.mix(True) != Wave.source():
        raise ValueError("clock input not recovered")
    return world.particle()

def _above_origin(world, x):
    """Post-hoc test on cuts known to start at time tag zero."""
    if x == -1:
        # The name at w may consist of gray fragments of different ages.
        # w and 0 alternate on this edge, initially directed w -> 0.
        center = world.ring.cells[0].name
        return center.tag + int(world.ring.black[-1] < 0) > 0
    name = world.ring.cells[x].name
    if not isinstance(name, Atom):
        raise ValueError("unexpected compound name away from the bar")
    return name.tag > 0


def peel(world, wave, right_first):
    """Undo two returns and peel exposed futures except the previous return.

    Restricted to minimal causal cuts grown from a zero-tag background.
    No Packet, reference state, counter vector or event log enters the routine.
    """
    r = world.radius
    indices = range(r, -r-1, -1) if right_first else range(-r, r+1)
    for _ in range(2):
        if not _above_origin(world, 0):
            raise Unready("no central event to peel")
        world = world.fire(0, back=True)
        while True:
            for x in indices:
                if x and _above_origin(world, x) and world.enabled(x, back=True):
                    world = world.fire(x, back=True)
                    wave = impulse(wave, x, back=True)
                    break
            else:
                break
    return world, wave


def tags_only(world, first, second, quarter, connected, right_first=True):
    """Independent alternative recovery test. First and second are bare waves."""
    world, wave = peel(world, second.mix(True), right_first)
    if wave.mix(True) != Wave.source():
        raise ValueError("second clock was not recovered from tags")
    if connected:
        signal, = first.ports()
        world = world.toggle(signal)
    world, wave = peel(world, first.mix(True).phase(-quarter), right_first)
    if wave.mix(True) != Wave.source():
        raise ValueError("first clock was not recovered from tags")
    return world.particle()
