"""M53 finite adjacent record transfers. Bit 5 is D, bit 6 stays reserved."""
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations

from .record_station import D


def data_bit(i):
    return D if i == 0 else 1 << (6+i)


def mark(flags, back=False):
    """The local slot must be empty on entry, full for the inverse write."""
    if bool(flags & 1) != back:
        raise BufferError("D not available for this direction")
    return flags ^ 1


def move(flags, edge, capacity, back=False):
    """Permit is full, empty. The stored value never enters the guard."""
    if not 0 <= edge < capacity:
        raise ValueError("no such memory link")
    if (flags >> edge) & 3 != (2 if back else 1):
        raise BufferError("no local transfer")
    return flags ^ (3 << edge)


def enabled(flags, capacity):
    return [j for j in range(capacity) if flags >> j & 3 == 1]


@lru_cache(maxsize=32768)
def exchange(v, edge):
    a, b = data_bit(edge), data_bit(edge+1)
    return v if bool(v & a) == bool(v & b) else v ^ a ^ b


def transfer(packet, edge):
    return {s: {exchange(v, edge): z for v, z in f.items()} for s, f in packet.items()}


@lru_cache(maxsize=32768)
def word(flags, v):
    """Read occupied cells furthest first, so the latest write is the low bit."""
    code = used = 0
    for j in reversed(range(flags.bit_length())):
        if flags >> j & 1:
            mask = data_bit(j)
            code = 2*code + int(bool(v & mask))
            used |= mask
    if v & ~(31 | used):
        raise ArithmeticError("unexpected data outside occupied slots")
    return code


@dataclass(frozen=True)
class Traffic:
    capacity: int
    before: tuple
    drain: tuple
    end: int

    def summary(self):
        transfers = sum(map(len, self.before))+len(self.drain)
        return {"hops_each_way": transfers, "before": self.before, "final": self.drain,
                "end_flags": self.end, "D_free": not self.end & 1,
                "data_bits": self.capacity+1, "vacancy_bits": self.capacity+1,
                "peak_full": self.end.bit_count()}


def traffic(capacity, writes, eager):
    """Choose among enabled local hops. No data or quantum probabilities."""
    if capacity < 0 or writes < 0:
        raise ValueError("negative storage request")
    flags, before = 0, []
    for _ in range(writes):
        steps = []
        while (eager or flags & 1) and (options := enabled(flags, capacity)):
            j = options[-1] if eager else options[0]
            flags = move(flags, j, capacity)
            steps.append(j)
        before.append(tuple(steps))
        flags = mark(flags)
    steps = []
    while options := enabled(flags, capacity):
        j = options[-1] if eager else options[0]
        flags = move(flags, j, capacity)
        steps.append(j)
    return Traffic(capacity, tuple(before), tuple(steps), flags)


def possible(flags, c):
    return ([-1] if not flags & 1 else []) + enabled(flags, c)


def symbolic(flags, labels, action, c, back=False):
    labels = list(labels)
    if action == -1:
        labels[0] = None if back else flags.bit_count()
        flags = mark(flags, back)
    else:
        flags = move(flags, action, c, back)
        j = action
        labels[j], labels[j+1] = labels[j+1], labels[j]
    return flags, tuple(labels)


def audit(c):
    """Exhaust occupancy graphs. Each token also carries its own arrival index."""
    start = (None,)*(c+1)
    known, pending = {0: start}, [0]
    arcs = squares = 0
    dead = []
    while pending:
        flags = pending.pop()
        labels = known[flags]
        if [i for i in labels[::-1] if i is not None] != list(range(flags.bit_count())):
            raise ArithmeticError("FIFO order violated")
        actions = possible(flags, c)
        if not actions:
            dead.append(flags)
        for act in actions:
            new, data = symbolic(flags, labels, act, c)
            if symbolic(new, data, act, c, True) != (flags, labels):
                raise ArithmeticError("noninvertible local operation")
            arcs += 1
            if new not in known:
                pending.append(new)
                known[new] = data
            if data != known[new]:
                raise ArithmeticError("schedules disagree")
        for a, b in combinations(actions, 2):
            ab = symbolic(*symbolic(flags, labels, a, c), b, c)
            ba = symbolic(*symbolic(flags, labels, b, c), a, c)
            if ab != ba:
                raise ArithmeticError("concurrent transfers interfere")
            squares += 1
    full = (1 << (c+1))-1
    if len(known) != full+1 or dead != [full]:
        raise ArithmeticError("wrong storage frontier")
    for eager in (True, False):
        outcome = traffic(c, c+1, eager)
        if outcome.end != full:
            raise ArithmeticError("did not reach full queue")
        try:
            traffic(c, c+2, eager)
        except BufferError:
            pass
        else:
            raise ArithmeticError("overwrite accepted")
    return {"external": c, "flags": len(known), "arcs": arcs, "diamonds": squares,
            "max_with_D_free": c, "max_accepted": c+1, "first_refusal": c+2,
            "hops_to_full": outcome.summary()["hops_each_way"]}


def classes(length):
    """Domain here is arbitrary binary words of known length."""
    outputs = tuple(range(1 << length))
    return {"length": length, "latest": len({x & 1 for x in outputs}),
            "parity": len({x.bit_count() % 2 for x in outputs}),
            "both": len({(x & 1, x.bit_count() % 2) for x in outputs}),
            "full": len(outputs)}
