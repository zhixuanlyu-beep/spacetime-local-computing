"""Certify the compiled probabilities and each bit of the transition."""
from collections import Counter
from hashlib import sha256

from .evidence import canonical, check
from .observer_circuit import encode, low_bits, pack
from .resident import Resident, State


def planes(rows):
    return tuple(sum(x << j for j, x in enumerate(col)) for col in zip(*rows, strict=True))


def propagate(gates, order, columns, count):
    data = list(columns)
    for i in order:
        gate = gates[i]
        mask = (1 << count)-1
        for w in gate.ports[:-1]:
            mask &= data[w]
        data[gate.ports[-1]] ^= mask
    return tuple(data)


def certify(device, roles):
    """Positions select an event before values are read. Hence all columns
    of initial data can use the same verified partial-order extension."""
    p = device.program
    if tuple(roles[g.kind] for g in p.gates) != p.witnesses:
        raise ValueError("missing primitive certificate")
    first_acc = p.width-device.registers
    for g in p.gates:
        if g.ports[-1] == 0 or any(w >= first_acc for w in g.ports[:-1]):
            raise ValueError("accumulator controls a transition")
    net = p.net()
    k = device.bits
    start, goal = [], []
    for s in range(1 << k):
        for u in (0, 1):
            start.append(device.frame(s, u, 0))
            goal.append(device.next_frame(s, u, 0))
    source, target = planes(start), planes(goal)
    examples = sorted({0, len(device.table)-1, (1 << k)-1})
    traces = []
    dirty = 0
    for policy, reverse in (("fifo", "lifo"), ("lifo", "fifo")):
        reference = None
        for s in examples:
            for u in (0, 1):
                pad = ((1 << device.registers)-1) ^ (s+u) % (1 << (device.registers-1))
                before = net.load(device.frame(s, u, pad))
                end = net.run(before, policy, outputs=p.outputs)
                if end.final.bits != device.next_frame(s, u, pad):
                    raise ValueError("scalar circuit")
                back = net.run(end.final, reverse, backward=True)
                if back.final != before:
                    raise ValueError("scalar inverse")
                dirty += 1
                pair = end.order, back.order
                if reference is None:
                    reference = pair
                elif pair != reference:
                    raise ValueError("data-dependent order")
        advance, undo = reference
        if (propagate(p.gates, advance, source, len(start)) != target or
                propagate(p.gates, undo, target, len(start)) != source):
            raise ValueError("port graph failed a transition column")
        traces.append({"scheduler": policy, "other_inverse": undo != advance[::-1],
                       "schedule_hash": sha256(canonical(reference)).hexdigest()})
    return {"gates": len(p.gates), "types": dict(Counter(g.kind for g in p.gates)),
            "depth": net.depth, "wires": p.width, "temporary": p.scratch, "state": k,
            "accumulator": device.registers, "contacts": p.width+sum(map(len, net.paths)),
            "preparation_x": device.reading(0).bit_count(),
            "cursor_bits": sum((n+1).bit_length() for n in net.ends),
            "dirty_round_trips": dirty, "rows_per_order": len(start), "traces": traces}


def bind(device, state, accumulator, u, inverse):
    # Resident packet order is clean private lanes, then input and outputs.
    p = device.program
    return State((0,)*p.scratch+(u,)+low_bits(state, device.bits)
                 +low_bits(accumulator, device.registers), device.ends if inverse else (0,)*p.width)


def apply(device, s, r, u, inverse):
    item = bind(device, s, r, u, inverse)
    end, trace, _ = device.run(item, "lifo" if inverse else "fifo", inverse)
    p = device.program
    if end.data[:p.scratch+1] != item.data[:p.scratch+1]:
        raise ValueError("dirty auxiliary or changed drive")
    packet = end.data[p.scratch+1:]
    return pack(packet[:device.bits]), pack(packet[device.bits:]), len(trace)


class Machine(Resident):
    """The state index and accumulator circulate as the mutable packet."""
    def __init__(self, compiled):
        super().__init__(compiled.program, 1)
        self.bits = compiled.bits
        self.registers = compiled.registers
        self.prepared = compiled.reading(0)


def stream(machine, drives, backward, weights, denominator):
    if len(drives) != len(weights) or len(backward) != len(drives):
        raise ValueError("missing drive or weight")
    s, r = 0, machine.prepared
    work = undo = 0
    visited = []
    for u, sample in zip(drives, weights, strict=True):
        s, r, events = apply(machine, s, r, u, False)
        check(r, encode(sample, denominator))
        work += events
        visited.append((s, r))
    for u in backward:
        s, r, events = apply(machine, s, r, u, True)
        undo += events
    if (s, r) != (0, machine.prepared):
        raise ValueError("reverse drive did not recover prepared packet")
    check(work, undo)
    return {"cuts": visited, "gates": len(drives)*machine.ng,
            "returns": work-len(drives)*machine.ng, "reverse_events": undo,
            "restored": True}
