"""Predict the circulating word, a return cut and local readouts without simulating guards."""
from dataclasses import dataclass

from .pulse_order import priority
from .stream_ring import unpacked


@dataclass(frozen=True)
class Cycle:
    inputs: tuple[str, str]
    extra: tuple[tuple[bool, ...], tuple[bool, ...]]
    length: int
    visits: int
    quotas: tuple[int, ...]

    def local_counts(self, side, visits):
        """Number of real F actions just as C finishes its visits-th action."""
        turns, remainder = divmod(visits, self.visits)
        n = turns*self.length
        if not remainder:
            return n
        for long in self.extra[side]:
            n += 1
            remainder -= not long
            if not remainder:
                return n
        raise ArithmeticError("missing closing event")


def predict(ring, entrance):
    """Each edge feeds its initially earlier endpoint. Both local queues
    are traversed oldest first. The second observer reads a cyclic shift.
    """
    a, b = (format(q, "03b") for q in entrance.queues)
    cells = unpacked(entrance.cells, ring.t-1)
    go = [[], []]
    for j, bit in zip(ring.fast[:-1], cells, strict=True):
        go[(entrance.black >> j) & 1].append(bit)
    left, right = "".join(go[0]), "".join(reversed(go[1]))
    inputs = (right+b+left+a, left+a+right+b)
    extra = tuple(tuple(ring.enabled and w[i-1] == "0" and u == "1"
                        for i, u in enumerate(w)) for w in inputs)
    length = len(inputs[0])
    visits = length-sum(extra[0])
    if any(v[-1] or length-sum(v) != visits for v in extra):
        raise ValueError("start at a closed visit on both sides")
    quotas = tuple(length if x in ring.fast else visits for x in range(ring.n))
    return Cycle(inputs, extra, length, visits, quotas)


def precedence(ring, start, cycle):
    """One proposed turn. The occurrence numbers are host coordinates only."""
    edges = {}

    def chain(seq):
        last = None
        for key in seq:
            row = edges.setdefault(key, set())
            if last is not None:
                row.add(last)
            last = key

    for path, k in (((ring.regions[0].center, *ring.slow, ring.regions[1].center),
                     cycle.visits), (ring.fast, cycle.length)):
        for x, y in zip(path, path[1:]):
            pair = (y, x) if (start.black >> x) & 1 else (x, y)
            chain((z, i) for i in range(k) for z in pair)
    for p, extra in zip(ring.regions, cycle.extra, strict=True):
        seq, visit = [], 0
        for i, opened in enumerate(extra):
            seq.append((p.fast, i))
            if not extra[i-1]:
                seq.append((p.middle, visit))
            if not opened:
                seq.append((p.center, visit))
                visit += 1
        chain(seq)
    if len(edges) != sum(cycle.quotas):
        raise ArithmeticError("wrong turn size")
    return edges


def extension(ring, start, cycle, high=False):
    return priority(precedence(ring, start, cycle), high)


def samples(ring, state, x, cycle, counts):
    j = 0 if x == ring.fast[-1] else 1
    i = counts[x] % cycle.length
    taken = (state.cells >> ring.ends[j]) & 1
    if taken != int(cycle.inputs[j][i]):
        raise ArithmeticError(("stream prediction", j, i))
    if (state.chords[j] == 0) != cycle.extra[j][i-1]:
        raise ArithmeticError(("unexpected second F", j, i))


def material_turn(ring, start, cycle, high=False):
    """Use the predicted event graph to drive the actual local transition table."""
    counts = [0]*ring.n
    state = start
    order, width = extension(ring, start, cycle, high)
    a, b = ring.fast[-1], ring.fast[0]
    for x, k in order:
        end = ring.move(state, x)
        if k != counts[x] or end is None or ring.move(end, x, back=True) != state:
            raise ArithmeticError(("illegal predicted event or inverse", x, k, state))
        if x == a or x == b:
            samples(ring, state, x, cycle, counts)
        counts[x] += 1
        state = end
    if tuple(counts) != cycle.quotas or start[:-1] != state[:-1]:
        raise ArithmeticError("direction or material did not return")
    for j in range(2):
        expected = tuple((turns+k) % 4 for k, turns in
                         zip(start.read(j), (cycle.length, cycle.visits), strict=True))
        if state.read(j) != expected:
            raise ArithmeticError("turn hands")
    return width
