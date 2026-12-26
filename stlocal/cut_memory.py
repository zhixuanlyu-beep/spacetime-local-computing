"""Cut recovery in a bounded M18 cone using initial arrows, never a forward log.

A registered aperture is a measurement convention. Scanning it to choose an
enabled inverse is observer work, not a new microscopic transition on the ring.
"""
from dataclasses import dataclass
from functools import cached_property

from .causal_clock import Background, impulse
from .dilation import Boundary, Unready
from .dyadic import Capacity
from .feedback import Wave

FIXED = {-2: 1, -1: 1, 0: -1}
EVENT_LIMIT = 2048


class Pattern(ValueError):
    """The proposed boundary code is not valid for this entry cut."""


@dataclass(frozen=True)
class Window:
    k: int
    mode: str = "paired"

    def __post_init__(self):
        if type(self.k) is not int or self.k not in (1, 2, 3):
            raise ValueError("one, two or three returns per packet")
        if self.mode not in ("fixed", "paired", "full"):
            raise ValueError("unknown record code")

    @property
    def left(self):
        return -8*self.k

    @property
    def right(self):
        return 4*self.k-1

    @cached_property
    def sources(self):
        return (*range(-4, self.left-1, -2), *range(3, self.right+1, 2))

    @cached_property
    def selected(self):
        if self.mode == "fixed":
            return ()
        if self.mode == "paired":
            return tuple(x if x < 0 else x-1 for x in self.sources)
        return tuple(i for i in range(self.left, self.right) if i not in FIXED)

    @cached_property
    def masks(self):
        return {i: 1 << j for j, i in enumerate(self.selected)}

    @property
    def width(self):
        return len(self.selected)

    def fit(self, world):
        if world.radius <= max(-self.left, self.right):
            raise Boundary("need a halo outside both arms")

    def validate(self, register):
        if type(register) is not int or not 0 <= register < (1 << self.width):
            raise ValueError("record is not a canonical bit string")

    def sign(self, i, register):
        """Read one initial arrow, using only a local record bit or fixed geometry."""
        if i in FIXED:
            return FIXED[i]
        if self.mode == "fixed" or self.mode == "paired" and i in (-3, 1):
            return 1 if (i < 0) != bool(i % 2) else -1
        if i in self.masks:
            return -1 if register & self.masks[i] else 1
        # Unstored member of the source pair. Its representative points
        # inward at the selected site before the optional preliminary move.
        anchor = i + (1 if i < 0 else -1)
        return 1 if register & self.masks[anchor] else -1

    def encode(self, world, register=0):
        """The same XOR writes a fresh record and uncomputes it at the end."""
        self.fit(world)
        self.validate(register)
        b = world.ring.black
        if world.active or world.ring.bridge != 1:
            raise Pattern("expected a dormant return cut")
        code = 0
        for i, mask in self.masks.items():
            if b[i] < 0:
                code |= mask
        for i in range(self.left, self.right):
            if self.sign(i, code) != b[i]:
                raise Pattern("boundary signs outside the selected code")
        return register ^ code

    def balances(self, world, register, central, active, right_first):
        """Stream remaining counts, using one accumulator along either arm.

        For an ordinary edge, (initial-current)/2 = c_left - c_right.
        An active central event also consumes the left edge of the bar.
        The exceptional balance is D[-2] = c[-2] - c[-1] - active.
        """
        b = world.ring.black
        for right in (right_first, not right_first):
            count = central
            if right:
                for i in range(self.right):
                    count -= (self.sign(i, register)-b[i])//2
                    yield i+1, count
            else:
                for i in range(-1, self.left-1, -1):
                    count += (self.sign(i, register)-b[i])//2
                    if i == -2:
                        count += active
                    yield i, count

    def next_site(self, world, right_first):
        """M18 request order with an explicit refusal at the observation boundary."""
        pending, expanded = [0], set()
        while pending:
            x = pending.pop()
            if not self.left <= x <= self.right:
                raise Boundary("requested ancestor outside aperture")
            if x in expanded:
                continue
            expanded.add(x)
            if world.enabled(x):
                return x
            pending.extend(sorted(world.inputs(x), reverse=not right_first))
        raise Unready("blocked inside aperture")


@dataclass
class Audit:
    """Optional write-only event evidence. No audit information is needed for recovery."""
    events: list
    scans: int = 0
    largest: int = 0


def step(world, site, back, field, audit, guard):
    after = world.fire(site, back=back)
    if guard:
        after.validate()
    if audit is not None:
        audit.events.append(site)
    return after, impulse(field, site, back) if field is not None else None


def advance(world, window, field=None, *, right=False, audit=None, guard=False,
            limit=EVENT_LIMIT):
    """Stop on k actual central firings. No time or counter is read at other sites."""
    window.fit(world)
    central = 0
    for _ in range(limit):
        site = window.next_site(world, right)
        world, field = step(world, site, False, field, audit, guard)
        central += int(site == 0)
        if central == window.k:
            return world, field
    raise Capacity("forward event budget")


def retreat(world, window, register, prior, field=None, *, right=True, audit=None,
            guard=False, limit=EVENT_LIMIT):
    """Undo one packet. Prior is None or the activity flag of the first packet.

    At a minimal return the central firing is last. Roll back that firing, then
    remove the exposed noncentral futures before attempting the previous return.
    No ancestor of that previous return can be exposed while it is still present.
    """
    window.fit(world)
    window.validate(register)
    if prior is not None and type(prior) is not bool:
        raise ValueError("expected an earlier branch flag or None")
    base = window.k if prior is not None else 0
    active_base = window.k if prior else 0
    remaining = limit
    for clocks in reversed(range(window.k)):
        if remaining <= 0:
            raise Capacity("reverse event budget")
        world, field = step(world, 0, True, field, audit, guard)
        remaining -= 1
        central = base+clocks
        active = active_base+clocks*int(world.active)
        while True:
            residual = False
            for site, count in window.balances(world, register, central, active, right):
                if audit is not None:
                    audit.scans += 1
                    audit.largest = max(audit.largest, count)
                if count < 0:
                    raise Pattern("negative event balance")
                if count == 0:
                    continue
                residual = True
                if world.enabled(site, True):
                    if remaining <= 0:
                        raise Capacity("reverse event budget")
                    world, field = step(world, site, True, field, audit, guard)
                    remaining -= 1
                    break
            else:
                if not central and residual:
                    raise Unready("positive balances blocked at origin")
                break
    return world, field


def port(field):
    active = field.ports()
    if len(active) != 1:
        raise Unready("a superposition requires a coherent switch")
    return active[0]


@dataclass(frozen=True)
class Observation:
    world: Background
    first: Wave
    second: Wave
    register: int


def send(start, window, quarter, connected, *, right=False, audits=(None, None), guard=False):
    register = window.encode(start)
    beam = Wave.source().mix()
    world, a = advance(start.particle(), window, beam, right=right, audit=audits[0], guard=guard)
    first = a.phase(quarter).mix()
    world = world.toggle(port(first) if connected else 0)
    world, b = advance(world, window, beam, right=right, audit=audits[1], guard=guard)
    return Observation(world, first, b.mix(), register)


def receive(end, window, quarter, connected, *, right=True, audits=(None, None), guard=False):
    signal = port(end.first) if connected else 0
    prior = end.world.active ^ bool(signal)
    world, b = retreat(end.world, window, end.register, prior, end.second.mix(True),
                       right=right, audit=audits[1], guard=guard)
    world, a = retreat(world.toggle(signal), window, end.register, None,
                       end.first.mix(True).phase(-quarter), right=right, audit=audits[0], guard=guard)
    start = world.particle()
    if a.mix(True) != Wave.source() or b.mix(True) != Wave.source():
        raise ValueError("field did not return")
    if window.encode(start, end.register):
        raise Pattern("uncleared boundary record")
    return start
