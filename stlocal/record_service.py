"""M53. The detector and a finite, adjacent, order-preserving memory service."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256

from .chamber_field import Setting
from .coherent_pulse import weight
from .evidence import canonical
from .issuer_checks import POLICIES, choose, front
from .local_issuer import Issuer
from .pulse_order import SHARED
from .record_effects import blocks, prefixes, sample
from .record_fifo import Traffic, mark, move, traffic, transfer, word
from .record_station import D, apply, incident


@dataclass(frozen=True)
class Service:
    events: tuple
    frames: tuple
    undo: tuple
    eager: bool
    tape: Traffic

    def summary(self):
        return {"work": len(self.events), "different_inverse": self.undo != self.events[::-1],
                "digest": sha256(canonical([self.events, self.undo])).hexdigest(),
                "memory": self.tape.summary()}


def issue(board, seed, x, visits, policy, capacity):
    """Generate permits with local tokens. The external grant policy orders ties."""
    if x not in board.ring.swaps or type(visits) is not int or visits < 1:
        raise ValueError("invalid station or horizon")
    start = board.entrance(board.ring.entrance(seed))
    tokens = start
    forward, frames, back, counts = [], [], [], Counter()
    for _ in range(100*board.ring.n*(visits+1)):
        pulse, tokens = choose(board, tokens, policy)
        counts[pulse] += 1
        forward.append(pulse)
        if pulse == (x, SHARED):
            frames.append(tokens)
            if len(frames) == visits:
                break
    else:
        raise OverflowError("undelivered detector request")
    other = POLICIES[POLICIES.index(policy) ^ 1]
    for _ in range(sum(counts.values())):
        pulse, tokens = choose(board, tokens, other, counts)
        back.append(pulse)
        counts[pulse] -= 1
    if tokens != start or any(counts.values()):
        raise ArithmeticError("permit recovery failed")
    eager = policy == "low"
    tape = traffic(capacity, visits, eager)
    return Service(tuple(forward), tuple(frames), tuple(back), eager, tape)


def unwrite(packet, index):
    """Use the outgoing left occupation while it is still locally present."""
    return {state: {v ^ (state.material[index]*D): z for v, z in field.items()}
            for state, field in packet.items()}


def shifts(columns, flags, capacity, route, back=False):
    for edge in reversed(route) if back else route:
        flags = move(flags, edge, capacity, back)
        columns = [transfer(packet, edge) for packet in columns]
    return columns, flags


def run(board, seed, x, service, clock, q, arm):
    if arm not in ("xor", "fresh", "echo"):
        raise ValueError("unknown memory service")
    ring, mode, tape = board.ring, Setting(q), service.tape
    detector, index = (x, SHARED), ring.swaps[x]
    initial = [incident(ring, seed, clock, a) for a in (0, 1)]
    packets, scale = initial, weight(initial[0])
    results, flags, j = [], 0, 0
    for pulse in service.events:
        if arm == "fresh" and pulse == detector:
            if not service.eager:
                packets, flags = shifts(packets, flags, tape.capacity, tape.before[j])
            flags = mark(flags)
        updates = [apply(ring, packet, pulse, 0, mode, x, True) for packet in packets]
        if updates[0][1] != updates[1][1]:
            raise ArithmeticError("unequal scale")
        scale <<= updates[0][1]
        packets = [p for p, _ in updates]
        if pulse == detector:
            if arm == "echo":
                packets = [unwrite(p, index) for p in packets]
            for p in packets:
                front(board, 0, service.frames[j], p)
            results.append(sample(packets, scale, index, arm, flags))
            j += 1
            if arm == "fresh" and service.eager and j < len(service.frames):
                packets, flags = shifts(packets, flags, tape.capacity, tape.before[j])
    if arm == "fresh":
        prefixes(results)
        packets, flags = shifts(packets, flags, tape.capacity, tape.drain)
        if flags != tape.end:
            raise ArithmeticError("storage did not compact")
        # Inspect data even on the last drain (possibly no further deliveries).
        after = blocks(*packets, scale, lambda _, k: str(word(flags, k)))
        if after != results[-1]["histories"]:
            raise ArithmeticError("altered exported records")
        packets, flags = shifts(packets, flags, tape.capacity, tape.drain, True)
    for pulse in service.undo:
        if pulse == detector and arm == "echo":
            packets = [unwrite(p, index) for p in packets]
        packets = [apply(ring, p, pulse, 0, mode, x, True, True)[0] for p in packets]
        if pulse == detector:
            j -= 1
            if arm == "fresh":
                flags = mark(flags, True)
                # Memory hops commute past all graph operations except this station.
                packets, flags = shifts(packets, flags, tape.capacity, tape.before[j], True)
    if packets != initial or flags or j != 0:
        raise ArithmeticError("restore failed")
    return results


def services(ring, seed, x, cfg):
    board = Issuer(ring, cfg["b"])
    return board, [issue(board, seed, x, cfg["visits"], p, cfg["visits"])
                   for p in cfg["policies"]]


def trial(board, seed, x, plans, clock, q):
    records = {}
    for arm in ("xor", "echo", "fresh"):
        first, second = (run(board, seed, x, service, clock, q, arm) for service in plans)
        if first != second:
            raise ArithmeticError(("order-dependent record", arm))
        records[arm] = first
    return records
