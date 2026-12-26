"""M30 graph execution without access to the analytic feasibility predictor."""
from dataclasses import dataclass, replace

from .causal_clock import background
from .dilation import Unready
from .dyadic import Capacity

EVENT_LIMIT = 2048
COUNTER_BITS = 8


def exterior(world):
    r = world.radius
    return sum(int(world.ring.black[i] < 0) << (i-1) for i in range(1, 2*r-1))


def prepare(r, word, center=None, gray=()):
    if (type(r) is not int or r < 3 or type(word) is not int or not 0 <= word < 1 << (2*r-2)
            or center is not None and (type(center) is not int or center not in range(4))):
        raise ValueError("bad carrier, ring or orientations")
    state = background(r, (0, 0, 0, 0), gray)
    cells, arrows = [], list(state.ring.black)
    for j, cell in enumerate(state.ring.cells):
        x = state.address(j)
        payload = 0 if center is None else center if x == 0 else (x*x+3*x+1) % 4
        cells.append(replace(cell, bits=payload))
    for j in range(2*r-2):
        arrows[j+1] = 1-2*((word >> j) & 1)
    ring = replace(state.ring, black=tuple(arrows), cells=tuple(cells))
    return replace(state, ring=ring).validate()


def pulses(levels):
    """A prescribed sequence of reversible toggle instructions, never a reset."""
    last, instructions = 0, []
    for value in levels:
        if type(value) is not int or value not in (0, 1):
            raise ValueError("expected binary levels")
        instructions.append(value ^ last)
        last = value
    return tuple(instructions)


@dataclass(frozen=True)
class Stop:
    state: object
    counters: tuple
    events: tuple
    status: str
    rejected: int | None


def attempt(world, right, limit):
    """One center return. Cyclic candidates never replace the last valid graph."""
    events, counters = [], [0]*len(world.ring.cells)
    def at(kind, x=None):
        return Stop(world, tuple(counters), tuple(events), kind, x)
    for _ in range(EVENT_LIMIT):
        try:
            x = world.prerequisite(right)
        except Unready:
            return at("blocked")
        if counters[x]+1 >= 1 << COUNTER_BITS:
            return at("counter", x)
        try:
            after = world.fire(x, limit=limit)
        except Capacity:
            return at("capacity", x)
        if after.fire(x, back=True, limit=limit) != world:
            return at("local_inverse", x)
        try:
            after.validate()
        except ValueError as exc:
            if str(exc) == "directed cycle":
                return at("cycle", x)
            raise
        counters[x] += 1
        events.append(x)
        world = after
        if x == 0:
            return at("ok")
    return at("events")


def rewind(world, counters, limit, right):
    """Recompute a future-site order from the terminal and charged counter frame."""
    r = world.radius
    if (len(counters) != len(world.ring.cells)
            or any(type(n) is not int or not 0 <= n < 1 << COUNTER_BITS for n in counters)):
        raise Capacity("bad frame")
    counts = list(counters)
    options = range(r, -r-1, -1) if right else range(-r, r+1)
    for _ in range(sum(counts)):
        for x in options:
            if counts[x] and world.enabled(x, True):
                world = world.fire(x, back=True, limit=limit)
                counts[x] -= 1
                break
        else:
            raise Unready("counts do not reach a valid cut")
    return world.validate()


def toggle(world, instruction):
    return world.particle() if instruction is None else world.toggle(instruction)


def undo(world, frames, instructions, limit, right):
    if len(frames) != len(instructions):
        raise ValueError("missing control")
    for counts, command in reversed(tuple(zip(frames, instructions, strict=True))):
        world = rewind(world, counts, limit, right)
        world = toggle(world, command)
    return world.validate()


def execute(initial, instructions, limit=16):
    """Compare both legal priorities and reverse even rejected partial attempts."""
    history, frames, alternate_frames = [], [], []
    world = backup = initial
    reason = "complete"
    for instruction in instructions:
        previous = world.active
        armed = toggle(world, instruction).validate()
        other = toggle(backup, instruction).validate()
        a, b = attempt(armed, False, limit), attempt(other, True, limit)
        frames.append(a.counters)
        alternate_frames.append(b.counters)
        world, backup = a.state, b.state
        row = {"on": int(armed.active), "signal": int(armed.active ^ previous),
               "order": a.events, "alternate": b.events, "status": a.status, "other": b.status,
               "rejected": [a.rejected, b.rejected], "word": exterior(a.state)}
        history.append(row)
        if (armed != other or a.status != b.status or
                a.status == "ok" and (world != backup or a.counters != b.counters)):
            reason = "disagreement"
            break
        if a.status != "ok":
            reason = a.status
            break
        if (world.ring.black[-2], world.ring.black[-1], world.ring.black[0], world.ring.bridge) != (1, 1, -1, 1):
            reason = "cut"
            break
    steps = instructions[:len(frames)]
    restored = []
    for end, counts, right in ((world, frames, True), (backup, alternate_frames, False)):
        try:
            restored.append(undo(end, counts, steps, limit, right) == initial)
        except ValueError:
            restored.append(False)
    return {"limit": limit, "returns": history, "status": reason, "restored": restored,
            "counter_bits": COUNTER_BITS*len(world.ring.cells)*len(frames)}
