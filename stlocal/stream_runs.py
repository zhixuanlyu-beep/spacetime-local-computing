"""Event-by-event audits of the M59 stream rule on shared and unaligned cuts."""
from collections import Counter, deque
from dataclasses import asdict
from itertools import combinations, product

from .chamber import Ring as Paired
from .stream_law import predict, samples
from .stream_ring import State, StreamRing, rise


def roots(ring, delayed):
    digits = (q for q in range(8) if not (ring.enabled and rise(q)))
    delays = tuple(product(digits, repeat=2)) if delayed else ((0, 0),)
    for word, data, pair in product(range(1 << len(ring.rim.board.exterior)),
                                    range(1 << (ring.t-1)), delays):
        bits = format(data, f"0{ring.t-1}b")
        yield (word, bits, pair), ring.entrance(word, bits, pair)


def mass(state):
    return state.cells.bit_count()+sum(q.bit_count() for q in state.queues)


def bare(state):
    return State(state.black, state.chords, state.queues, state.cells)


def closure(ring):
    """Exhaust the union of components. Hands have translation symmetry.

    Choices and commuting squares use physical hands. Only membership in
    the work queue ignores them. Both time directions are explored.
    """
    starts = [a for _, a in roots(ring, True)]
    known, pending = set(starts), deque(starts)
    if len(known) != len(starts):
        raise ArithmeticError("duplicate entrances")
    edges, diamonds, peak, active = [0, 0], [0, 0], [0, 0], [0, 0, 0]
    populations, hist = Counter(), [Counter(), Counter()]
    while pending:
        src = pending.popleft()
        ring.audit(src)
        size = mass(src)
        populations[size] += 1
        active[sum(d != -1 for d in src.chords)] += 1
        for reverse in (False, True):
            choices = ring.choices(src, reverse)
            if not choices:
                raise ArithmeticError(("deadlock", reverse, src))
            edges[reverse] += len(choices)
            hist[reverse][len(choices)] += 1
            peak[reverse] = max(peak[reverse], len(choices))
            for x, dst in choices.items():
                if mass(dst) != size or ring.move(dst, x, not reverse) != src:
                    raise ArithmeticError(("broken inverse or occupation", reverse, x, src))
                core = bare(dst)
                if core not in known:
                    known.add(core)
                    pending.append(core)
            for (x, a), (y, b) in combinations(choices.items(), 2):
                result = ring.move(a, y, reverse)
                if result is None or result != ring.move(b, x, reverse):
                    raise ArithmeticError(("noncommuting actions", reverse, x, y, src))
                diamonds[reverse] += 1
    if edges[0] != edges[1] or diamonds[0] != diamonds[1]:
        raise ArithmeticError("inconsistent bidirectional totals")
    return dict(roots=len(starts), cuts=len(known), edges=edges, squares=diamonds,
                peak=peak, active=active, mass=sorted(populations.items()),
                choices=[sorted(v.items()) for v in hist])


def reverse_prefix(ring, state, counts, high):
    """Only the down-set boundary is supplied. No forward order or control stream."""
    remaining = list(counts)
    order = range(ring.n-1, -1, -1) if high else range(ring.n)
    path = []
    for _ in range(sum(remaining)):
        for x in order:
            if not remaining[x]:
                continue
            past = ring.move(state, x, back=True)
            if past is not None:
                break
        else:
            raise ArithmeticError(("reverse blocked", remaining, state))
        remaining[x] -= 1
        path.append(x)
        state = past
    return state, path


def free(ring, start, closes, high=False, detail=False):
    """No per-site quotas. Stop immediately at A's specified C event."""
    if type(closes) is not int or closes < 1:
        raise ValueError("positive number of closures required")
    p = predict(ring, start)
    path, observed, counts = [], [], [0]*ring.n
    state = start
    a, b = ring.regions
    order = range(ring.n-1, -1, -1) if high else range(ring.n)
    bound = ring.n*(2*(closes+ring.s+2)+ring.t+2)
    while counts[a.center] < closes:
        for x in order:
            end = ring.move(state, x)
            if end is not None:
                break
        else:
            raise ArithmeticError(("no event", state))
        if len(path) >= bound:
            raise ArithmeticError("rim-count bound exceeded")
        if x in (a.fast, b.fast):
            samples(ring, state, x, p, counts)
        counts[x] += 1
        path.append(x)
        if x == a.center or x == b.center:
            j = int(x == b.center)
            f = counts[ring.regions[j].fast]
            expected = (p.local_counts(j, counts[x]), ((start.read(j)[0]+f) % 4,
                                                      (start.read(j)[1]+counts[x]) % 4))
            if (f, end.read(j)) != expected:
                raise ArithmeticError(("incorrect local reading", j, f, end, expected))
            if not j:
                observed.append((len(path), f, *end.read(0), int(state.chords[0] == 1), end.queues[0]))
        state = end
    restored, inverse = reverse_prefix(ring, state, counts, not high)
    if restored != start:
        raise ArithmeticError(("prefix did not undo", start, restored))
    row = dict(events=len(path), counts=counts, stop=state, read=observed,
               inverse_reorders=inverse != path[::-1])
    if detail:
        row.update(path=path, undo=inverse)
    return row


def compare(ring, start, count, detail=False):
    low, high = (free(ring, start, count, priority, detail) for priority in (False, True))
    if [v[1:] for v in low["read"]] != [v[1:] for v in high["read"]]:
        raise ArithmeticError(("disagreeing readings", start))
    return low, high


def lost_cell():
    """Same C output modulo deleting the oldest bit. Its inverse needs that bit."""
    ring = StreamRing(2, 2)
    examples = []
    for q in (2, 6):
        now = ring.entrance(0, "0", (q, 0))
        past = ring.move(now, 0, True)
        if past is None or ring.move(past, 0) != now:
            raise ArithmeticError("missing predecessor")
        examples.append(dict(now=now, past=past))
    if examples[0]["past"].chords[0] != 1 or examples[1]["past"].chords[0] != -1:
        raise ArithmeticError("missing ambiguity")
    return examples


def mismatch(s, t, high):
    """M43 negative control. A always opens a chord and B never does."""
    ring = Paired(s, t)
    start = state = ring.entrance(0)
    path, counts = [], [0]*ring.n
    order = range(ring.n-1, -1, -1) if high else range(ring.n)
    seen = set()
    while state not in seen:
        seen.add(state)
        fixed = (1 ^ (state.half & 1), (state.half >> 1) & 1)
        for x in order:
            other = ring.move(state, x, fixed)
            if other is not None:
                break
        else:
            return dict(s=s, t=t, high=high, path=path, counts=counts, stop=asdict(state))
        counts[x] += 1
        path.append(x)
        state = other
    raise ArithmeticError(("unexpected cycle for unequal fixed selectors", start))
