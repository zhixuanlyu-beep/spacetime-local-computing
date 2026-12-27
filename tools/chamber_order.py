"""Independent event-order implementation for M43. No direction interpreter imports."""
from heapq import heapify, heappop, heappush
from math import comb, gcd
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_active import fingerprint
from check_observer_graphs import require


def unpack(key):
    s, t, bits = map(int, key.split("/"))
    return s, t, [bits >> i & 1 for i in range(s+t-2)]


def order_spec(key, selectors, b):
    """Expand chamber words into event identifiers, reading no simulated cuts."""
    s, t, bits = unpack(key)
    n = s+t+4
    k = len(selectors)
    counts = [2*k]*n
    for j in range(s+3, n-1):
        counts[j] = 3*k
    vertices, sites = [], []
    for x, num in enumerate(counts):
        vertices.append(list(range(len(sites), len(sites)+num)))
        sites.extend([x]*num)
    incoming, children = [set() for _ in sites], [set() for _ in sites]

    def chain(seq):
        for x, y in zip(seq, seq[1:]):
            incoming[y].add(x)
            children[x].add(y)

    for segment in vertices:
        chain(segment)
    for j, arrow in zip([*range(1, s), *range(s+3, n-2)], bits, strict=True):
        first, second = (j+1, j) if arrow else (j, j+1)
        chain([v for pair in zip(vertices[first], vertices[second], strict=True) for v in pair])
    for c, w, f, slow, policy in ((0, n-1, n-2, 1, selectors), (s+1, s+2, s+3, s, [b]*k)):
        chain([z for pair in zip(vertices[slow], vertices[c], strict=True) for z in pair])
        seq = []
        vi = {j: iter(vertices[j]) for j in (c, w, f)}
        for h in policy:
            for active in (h, 1-h):
                seq.extend(next(vi[j]) for j in ((f, w, f, c) if active else (f, w, c)))
        chain(seq)
    return sites, incoming, children


def priority(spec, high=False, backward=False, keep=None, stop_at=None):
    site, incoming, children = spec
    n = len(site)
    if backward:
        incoming, children = children, incoming
    included = set(range(n)) if keep is None else set(keep)
    remaining = [len(parents & included) for parents in incoming]
    sign = -1 if high else 1
    ready = [(site[x]*sign, x) for x in included if not remaining[x]]
    heapify(ready)
    trace, ids, closing = [], [], 0
    while ready:
        _, x = heappop(ready)
        trace.append(site[x])
        ids.append(x)
        if site[x] == 0:
            closing += 1
            if closing == stop_at:
                return trace, ids
        for y in children[x] & included:
            remaining[y] -= 1
            if not remaining[y]:
                heappush(ready, (site[y]*sign, y))
    require(len(ids) == len(included), "cycle in secondary order")
    return trace, ids


def ideal_counts(spec):
    sites, incoming, _ = spec
    masks = [sum(1 << x for x in parents) for parents in incoming]
    n = len(sites)
    queue, ways = [0], {0: 1}
    steps = diamonds = 0
    for cut in queue:
        choices = 0
        for i, needed in enumerate(masks):
            bit = 1 << i
            if not cut & bit and not needed & ~cut:
                nxt = cut | bit
                if nxt not in ways:
                    ways[nxt] = 0
                    queue.append(nxt)
                ways[nxt] += ways[cut]
                choices += 1
        steps += choices
        diamonds += comb(choices, 2)
        require(choices or cut == (1 << n)-1, "stuck ideal")
    return {"ideals": len(queue), "arcs": steps, "orders": ways[(1 << n)-1], "diamonds": diamonds}


def particles(key, trace):
    s, t, _ = unpack(key)
    right = s+t+2
    labels = list(range(t-1))
    sampled = []
    for x in trace:
        if x == right:
            sampled.append(labels[-1])
        elif s+3 < x < right:
            j = x-(s+3)
            labels[j-1], labels[j] = labels[j], labels[j-1]
    return labels, sampled[::3]


def audit_geometry(key, case):
    s, t, _ = unpack(key)
    law = case["law"]
    require(law["period"] == (t-1)//gcd(t-1, 3), "material period")
    for code, record in case["cases"].items():
        h, b = map(int, code)
        graph = order_spec(key, [h], b)
        traces = []
        for high in (False, True):
            order, _ = priority(graph, high)
            back, _ = priority(graph, not high, True)
            require(len(order) == record["events"] == 2*s+3*t+8, "pair length")
            labels, pulses = particles(key, order)
            require(labels == law["permutation"] and pulses == [law["source"]], "label transport")
            traces.append({"forward": order, "reverse": back, "other": order[::-1] != back})
        require(fingerprint(traces) == record["schedules"], "priority orders")
        if "audit" in record:
            for label, value in ideal_counts(graph).items():
                require(value == record["audit"][label], "independent ideal count")
        else:
            for high, free in enumerate(record["free"]):
                times = len(free["samples"])
                path, _ = priority(order_spec(key, [h]*(times+s+t+2), b), bool(high), stop_at=2*times)
                require(len(path) == free["events"] and particles(key, path)[1] == free["samples"],
                        "unrestricted walk")
                require([path.count(i) for i in range(s+t+4)] == free["counts"], "site work")


def live_order(key, b, expected, signals):
    s, t, _ = unpack(key)
    k = len(signals)
    # Extra occurrences merely keep the exterior open. The stop test is the
    # second C of A, so later choices of A's chord are unreachable.
    graph = order_spec(key, signals+[0]*(s+t+2), b)
    for high, record in enumerate(expected):
        actual, ids = priority(graph, bool(high), stop_at=2*k)
        inverse, _ = priority(graph, not high, True, ids)
        require(fingerprint([actual, inverse]) == record["orders"], "live event sequence")
        require(len(actual) == record["events"] and [actual.count(i) for i in range(s+t+4)] ==
                record["counts"], "live work")
        require((actual[::-1] != inverse) == record["other_inverse"], "scheduler")
        require(signals == record["chords"], "physical chord sequence")
