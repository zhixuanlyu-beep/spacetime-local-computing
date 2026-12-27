"""Classical issuer for M46. Only (site, selector) reaches the device.

A vertex is (site, occurrence at the physical station, optional control).
Two copies of an interior act have different controls. No other station
gets a gate controlled by the field at A. The issuer knows the entrance
directions and B but does not get the field or occupations.
"""
from heapq import heapify, heappop, heappush

from .chamber_law import instructions, quotas

SHARED = -1


def precedence(ring, start, b, pairs=1, single=None):
    if (type(pairs) is not int or pairs < 1 or b not in (0, 1)
            or single not in (None, 0, 1)):
        raise ValueError("invalid issuer")
    before = {}
    sizes = quotas(ring)
    a = ring.a

    def chain(path):
        last = None
        for e in path:
            before.setdefault(e, set())
            if last is not None:
                before[e].add(last)
            last = e

    for h in ((0, 1) if single is None else (single,)):
        def event(x, k):
            inside = (x == a.middle or x == a.fast and k % 3 != 0
                      or x == a.center and k % 2 == 0)
            return x, k, h if inside else SHARED

        for x, n in enumerate(sizes):
            chain(event(x, k) for k in range(n*pairs))
        for path in (ring.fast, ring.slow):
            for x, y in zip(path, path[1:]):
                order = (y, x) if start.black >> x & 1 else (x, y)
                chain(event(j, k) for k in range(sizes[x]*pairs) for j in order)
        for r, v in zip(ring.regions, (h, b), strict=True):
            chain(event(j, k) for k in range(2*pairs) for j in (r.slow, r.center))
            roles = {"F": r.fast, "W": r.middle, "C": r.center}
            counters = {x: iter(range(sizes[x]*pairs)) for x in roles.values()}
            route = [roles[name] for _, name in instructions(v)]
            chain(event(x, next(counters[x])) for _ in range(pairs) for x in route)
    return before


def inverse_order(before, ideal):
    """Reverse only the specified down-set, not a supplied execution order."""
    after = {e: set() for e in ideal}
    for e in ideal:
        if not before[e] <= ideal:
            raise ValueError("not a causal prefix")
        for parent in before[e]:
            after[parent].add(e)
    return after


def priority(before, high=False, stop=None):
    """Linear extension by site and occurrence. Return the peak queue as well."""
    degree = {e: len(parents) for e, parents in before.items()}
    children = inverse_order(before, before.keys())
    sign = -1 if high else 1

    def key(e):
        return tuple(sign*k for k in e), e

    ready = [key(e) for e in before if not degree[e]]
    heapify(ready)
    result, width = [], 0
    while ready:
        width = max(width, len(ready))
        _, e = heappop(ready)
        result.append(e)
        if e == stop:
            return result, width
        for child in children[e]:
            degree[child] -= 1
            if not degree[child]:
                heappush(ready, key(child))
    if stop is not None or len(result) != len(before):
        raise ArithmeticError("missing stop or cyclic issuer")
    return result, width


def stream_order(ring, start, b, pairs, high):
    """A finite issuer implementation with a spare interval at every station."""
    length = pairs+ring.n+1
    before = precedence(ring, start, b, length)
    stop = (ring.a.center, 2*pairs-1, SHARED)
    path, peak = priority(before, high, stop)
    if any(k >= (length-1)*quotas(ring)[x] for x, k, _ in path):
        raise OverflowError("issuer padding exhausted")
    inverse, back_peak = priority(inverse_order(before, set(path)), not high)
    return path, inverse, {"nodes": len(before), "arcs": sum(map(len, before.values())),
                           "peak_ready": peak, "peak_reverse": back_peak}
