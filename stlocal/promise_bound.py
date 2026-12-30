"""M63 lower bound. Optimize only intervals that actually reach the next hit."""
from functools import lru_cache

import numpy as np


@lru_cache(12)
def geometry(widths, cap, slots):
    if not 1 <= len(widths) <= 16 or min(widths) < 1 or cap < 1 or slots < 1:
        raise ValueError("bad promise geometry")
    feasible = [(0, 0, 0)]
    for i, width in enumerate(widths):
        feasible += [(mask | (1 << i), used+width, n+1) for mask, used, n in feasible
                     if n < slots and used+width <= cap]
    masks = np.array([m for m, _, _ in feasible], dtype=np.int32)
    counts = np.array([n for _, _, n in feasible], dtype=np.int32)
    pairs = []
    for i in range(len(widths)):
        hi = np.flatnonzero(masks & (1 << i))
        lo = np.searchsorted(masks, masks[hi] ^ (1 << i))
        if len(hi) and not np.array_equal(masks[lo] ^ (1 << i), masks[hi]):
            raise ArithmeticError("not downward closed")
        pairs.append((lo, hi))
    return masks, [(counts != 0)*(6+fit)+2*counts for fit in (0, 1)], pairs


def quote(tasks, sequence, cap, slots, route):
    """Evaluate a claimed path from scratch in absolute costs."""
    if len(route) != len(sequence)+1 or route[0] or route[-1]:
        raise ValueError("uncleared promise")
    bill = 0
    for j, key in enumerate(sequence):
        before, after = route[j:j+2]
        if (after < 0 or after >> len(tasks) or after.bit_count() > slots or
                (before ^ after) & ~(1 << key) or
                sum(t.size for i, t in enumerate(tasks) if after >> i & 1) > cap):
            raise ValueError("infeasible retention")
        call = tasks[key]
        bill += call.service
        if before:
            bill += 2*before.bit_count()+6+int(call.size <= cap)
        if before >> key & 1:
            bill += 1
        else:
            bill += call.load
            if after >> key & 1:
                bill += 3 if before else 9
    return bill


def bound(tasks, sequence, cap, slots):
    """Forward DP in cold savings. Reconstruct an optimum by recording its predecessors."""
    if len({c.tag for c in tasks}) != len(tasks) or not all(0 <= i < len(tasks) for i in sequence):
        raise ValueError("ambiguous task labels")
    masks, rent, pairs = geometry(tuple(c.size for c in tasks), cap, slots)
    value = np.full(len(masks), -(1 << 54), dtype=np.int64)
    value[0] = 0
    predecessors = []
    cold = 0
    for i in sequence:
        call = tasks[i]
        cold += call.load+call.service
        value -= rent[int(call.size <= cap)]
        lower, upper = pairs[i]
        if not len(upper):
            predecessors.append(None)
            continue
        # Before the request: lower is a miss, upper is a paid hit.
        # After the request: keep the requested item or let its promise end.
        miss, hit = value[lower], value[upper]+call.load-1
        old = np.zeros(len(masks), dtype=np.uint8)
        old[lower] = hit > miss
        value[lower] = np.maximum(miss, hit)
        miss -= 3
        if lower[0] != 0:
            raise ArithmeticError("missing single-item state")
        miss[0] -= 6
        old[upper] = hit > miss
        value[upper] = np.maximum(miss, hit)
        predecessors.append(np.packbits(old, bitorder="little").tobytes())
    optimum = cold-int(value[0])
    route = [0]
    for key, prev in zip(reversed(sequence), reversed(predecessors), strict=True):
        index = int(masks.searchsorted(route[-1]))
        was_hit = prev and ((prev[index >> 3] >> (index & 7)) & 1)
        route.append((route[-1] & ~(1 << key)) | (int(bool(was_hit)) << key))
    route.reverse()
    if quote(tasks, sequence, cap, slots, route) != optimum or not 0 <= optimum <= cold:
        raise ArithmeticError("invalid promise witness")
    return {"best": optimum, "states": len(masks), "path": route}
