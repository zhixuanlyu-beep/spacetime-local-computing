"""M43 audit. Finite ideals are a verifier's window, never a transition guard."""
from collections import Counter
from hashlib import sha256
from math import comb

from .chamber_law import (frontier, instructions, material_law, predecessors, predicted_trajectory,
                          quotas)
from .evidence import canonical


def increment(counts, x):
    return counts[:x]+(counts[x]+1,)+counts[x+1:]


def brute(ring, first, controls, limit):
    """All ideals of the predicted poset versus all legal local moves inside the window."""
    expected = predecessors(ring, first, controls)
    sizes = quotas(ring)
    initial = (0,)*ring.n
    states, ways = {initial: (first, None)}, {initial: 1}
    queue, arcs, diamonds, pending = [initial], 0, 0, 0
    for counts in queue:
        state, sample = states[counts]
        ring.audit(state)
        anticipated = frontier(counts, expected)
        found = set()
        for x, k in enumerate(counts):
            after = ring.move(state, x, controls)
            if after is None:
                continue
            if k == sizes[x]:
                pending += 1
                continue
            arcs += 1
            found.add(x)
            if ring.move(after, x, controls, back=True) != state:
                raise ArithmeticError("not a local inverse")
            pulse = ring.sample(state, x)
            if sample is not None and pulse is not None:
                raise ArithmeticError("two opening controls")
            update = (after, sample if pulse is None else pulse)
            position = increment(counts, x)
            if position not in states:
                if len(queue) >= limit:
                    raise OverflowError("ideal limit")
                queue.append(position)
                states[position] = update
                ways[position] = 0
            if states[position] != update:
                raise ArithmeticError("different graph or material at one ideal")
            ways[position] += ways[counts]
        if found != anticipated:
            raise ArithmeticError(("different predecessors", counts, found, anticipated))
        if not found and counts != sizes:
            raise ArithmeticError("early terminal")
        # Both orders are forced by the same predecessor lists and their
        # common target is checked by the unique entry in states.
        diamonds += comb(len(found), 2)
    if queue[-1] != sizes:
        raise ValueError("missing final cut")
    last, source = states[sizes]
    closed(ring, first, last, source)
    return {"ideals": len(states), "arcs": arcs, "orders": ways[sizes],
            "diamonds": diamonds, "already_enabled_outside": pending}


def closed(ring, start, end, source):
    law = material_law(ring, start)
    history, labels = predicted_trajectory(law, start.material, 1)
    if (source != history[0] or end.material != labels or end.half != start.half
            or end.chords != start.chords or end.black != start.black):
        raise ArithmeticError(("pair did not close", source, history, end, start))


def walk(ring, start, controls, high=False, back=False):
    """Priority walk until the prescribed comparison boundary."""
    remaining = list(quotas(ring))
    sites = list(range(ring.n))
    if high:
        sites.reverse()
    state = start
    order, words, sample, edits = [], [[], []], [], []
    for _ in range(sum(remaining)):
        for x in sites:
            if not remaining[x]:
                continue
            nxt = ring.move(state, x, controls, back)
            if nxt is None:
                continue
            if ring.move(nxt, x, controls, not back) != state:
                raise ArithmeticError("failed immediate inverse")
            ring.audit(nxt)
            before, after = (nxt, state) if back else (state, nxt)
            event = ring.label(before, x)
            if event:
                side, half, role = event
                words[side].append((half, role))
                a, b = before.chords[side], after.chords[side]
                if (a == -1) != (b == -1):
                    edits.append((side, half, role, int(a == -1)))
            pulse = ring.sample(before, x)
            if pulse is not None:
                sample.append(pulse)
            remaining[x] -= 1
            order.append(x)
            state = nxt
            break
        else:
            raise ValueError("unfinished visit")
    if len(sample) != 1:
        raise ValueError("sample count")
    for side, h in enumerate(controls):
        step = -1 if back else 1
        if tuple(words[side][::step]) != instructions(h):
            raise ArithmeticError("unexpected local event sequence")
    if sorted(edits) != sorted((s, 1-h, phase, flag) for s, h in enumerate(controls)
                               for phase, flag in (("F", 1), ("C", 0))):
        raise ArithmeticError("wrong edge changes")
    if back:
        closed(ring, state, start, sample[0])
    else:
        closed(ring, start, state, sample[0])
    return state, tuple(order), tuple(words[0]), sample[0]


def priority_check(ring, first, controls):
    traces = []
    for high in (False, True):
        last, path, code, source = walk(ring, first, controls, high)
        before, undo, reverse_code, restored = walk(ring, last, controls, not high, True)
        if before != first or reverse_code[::-1] != code or source != restored:
            raise ArithmeticError("incompatible inverse")
        traces.append({"forward": path, "reverse": undo, "other": undo != path[::-1]})
    if traces[0]["forward"] == traces[1]["forward"]:
        raise ArithmeticError("priorities not exercised")
    return {"schedules": sha256(canonical(traces)).hexdigest(), "events": len(path),
            "other_inverse": sum(t["other"] for t in traces), "word": code, "sample": source}


def ongoing(ring, first, controls, pairs, high=False):
    """No quota or reset. Stop on A's own closing event only."""
    state, sample, counts, end_a = first, [], Counter(), 0
    sites = list(range(ring.n))
    if high:
        sites.reverse()
    for i in range(20*ring.n*(pairs+1)):
        for x in sites:
            nxt = ring.move(state, x, controls)
            if nxt is None:
                continue
            pulse = ring.sample(state, x)
            if pulse is not None:
                sample.append(pulse)
            if x == ring.a.center and state.half & 1:
                end_a += 1
            counts[x] += 1
            state = nxt
            break
        else:
            raise ArithmeticError("deadlock without a window")
        if end_a == pairs:
            break
    if end_a != pairs:
        raise OverflowError("A did not finish")
    expected, _ = predicted_trajectory(material_law(ring, first), first.material, pairs)
    if tuple(sample) != expected or counts[ring.a.fast] != 3*pairs:
        raise ArithmeticError("free run mismatch")
    return {"events": i+1, "samples": sample, "counts": [counts[j] for j in range(ring.n)],
            "outside_boundary": state.black != first.black or state.chords != first.chords
            or state.half != 0}
