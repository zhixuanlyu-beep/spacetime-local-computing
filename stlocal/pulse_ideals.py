"""Audit paired M46 cuts with symbolic edge labels, independently of amplitudes."""
from collections import Counter
from math import comb

from .chamber_checks import closed
from .chamber_law import material_law
from .pulse_order import SHARED, precedence


def bitsets(before):
    events = sorted(before)
    bits = {e: 1 << j for j, e in enumerate(events)}
    return [(bits[e], sum(bits[p] for p in before[e]), e) for e in events]


def order_count(before):
    """Plain number of extensions of a single branch. No pulse semantics."""
    rules = bitsets(before)
    queue, ways = [0], {0: 1}
    for done in queue:
        for bit, parents, _ in rules:
            if not (bit & done or parents & ~done):
                nxt = bit | done
                if nxt not in ways:
                    queue.append(nxt)
                    ways[nxt] = 0
                ways[nxt] += ways[done]
    return ways[(1 << len(rules))-1]


def advance(ring, states, b, e, source):
    x, k, sel = e
    out = list(states)
    for h in ((0, 1) if sel == SHARED else (sel,)):
        state = states[h]
        after = ring.move(state, x, (h, b))
        if after is None or ring.move(after, x, (h, b), True) != state:
            raise ArithmeticError(("pulse geometry or inverse", e, h, state))
        if ring.sample(state, x) != (source if x == ring.a.fast and k == 0 else None):
            raise ArithmeticError("wrong incident label")
        out[h] = after
    if out[0].material != out[1].material:
        raise ArithmeticError("material permutation leaked the selector")
    if x == ring.a.center and k == 1 and out[0] != out[1]:
        raise ArithmeticError("residual graph label after final C")
    return tuple(out)


def explore(ring, start, b, limit):
    before = precedence(ring, start, b)
    rules = bitsets(before)
    full = (1 << len(rules))-1
    source = material_law(ring, start)["source"]
    area = {ring.a.center, ring.a.middle, ring.a.fast}
    masks = [sum(bit for bit, _, (x, _, sel) in rules if x in area and sel in (SHARED, h))
             for h in (0, 1)]
    values, queue, ways = {0: (start, start)}, [0], {0: 1}
    tally = Counter()
    ranks = Counter()
    for done in queue:
        states = values.pop(done)
        for s in states:
            ring.audit(s)
        a, c = ((done & mask).bit_count() for mask in masks)
        ranks[10*a+c] += 1
        tally["unequal"] += a != c
        tally["halves"] += bool((states[0].half ^ states[1].half) & 1)
        tally["different_graph"] += states[0] != states[1]
        choices = 0
        for bit, parents, e in rules:
            if bit & done or parents & ~done:
                continue
            choices += 1
            after = advance(ring, states, b, e, source)
            nxt = done | bit
            if nxt not in ways:
                if len(queue) >= limit:
                    raise OverflowError("issuer ideal bound")
                queue.append(nxt)
                values[nxt], ways[nxt] = after, 0
            # FIFO by ideal size. Every added pulse is checked from both
            # parents of every diamond before the target is popped.
            if values[nxt] != after:
                raise ArithmeticError("order-dependent graph")
            ways[nxt] += ways[done]
            tally["conditional"] += e[2] != SHARED
        if done == full:
            closed(ring, start, states[0], source)
            closed(ring, start, states[1], source)
        elif not choices:
            raise ArithmeticError("premature stop")
        tally["arcs"] += choices
        tally["diamonds"] += comb(choices, 2)
    return {"nodes": len(before), "ideals": len(queue), "orders": ways[full], **tally,
            "single": [order_count(precedence(ring, start, b, single=h)) for h in (0, 1)],
            "rank_counts": sorted(ranks.items())}
