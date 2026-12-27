"""Independent M46 audit, constructed by gluing two existing single-sector orders."""
from collections import Counter
from heapq import heapify, heappop, heappush
from math import comb

from chamber_order import ideal_counts, order_spec, unpack
from check_observer_graphs import require

PRIORITIES = ("low", "high", "first", "defer")
WORDS = ("FWCFWFC", "FWFCFWC")


def glue(key, b, length=1):
    s, t, _ = unpack(key)
    n = s+t+4
    g = {}
    for h in (0, 1):
        sites, incoming, _ = order_spec(key, [h]*length, b)
        counts, renamed = Counter(), []
        for x in sites:
            k = counts[x]
            counts[x] += 1
            shared = x not in (0, n-1, n-2) or x == 0 and k % 2 or x == n-2 and k % 3 == 0
            renamed.append((x, k, -1 if shared else h))
        for i, e in enumerate(renamed):
            g.setdefault(e, set()).update(renamed[j] for j in incoming[i])
    return g


def children(g):
    out = {e: set() for e in g}
    for e, ps in g.items():
        for parent in ps:
            out[parent].add(e)
    return out


def chart(h, rank):
    """Remaining chord, two internal directions and parity on the incident rim."""
    first, second = ("FWFC", "FWC") if h else ("FWC", "FWFC")
    half = rank >= len(first)
    piece = second if half else first
    offset = rank-len(first) if half else rank
    trail = WORDS[h][:rank]
    chord = -1 if len(piece) == 3 or not offset else offset % 2
    return int(half), chord, offset, trail.count("F") % 2


def ideal_audit(key, b, primary, local):
    s, t, _ = unpack(key)
    n = s+t+4
    g = glue(key, b)
    trio = glue(key, b, 3)
    out = children(trio)

    def divide(e):
        x, k, sel = e
        size = 3 if s+3 <= x <= n-2 else 2
        return k//size, (x, k % size, sel)

    bits = {e: 1 << j for j, e in enumerate(g)}
    deps = [(bits[e], sum(bits[p] for p in ps)) for e, ps in g.items()]
    prior, later = [], []
    for e in trio:
        j, _ = divide(e)
        if j == 0 and all(divide(v)[0] for v in out[e]):
            prior.append(sum(bits[divide(v)[1]] for v in out[e] if divide(v)[0] == 1))
        if j == 2 and all(divide(v)[0] < 2 for v in trio[e]):
            later.append(sum(bits[divide(v)[1]] for v in trio[e] if divide(v)[0] == 1))
    masks = [sum(k for (x, _, sel), k in bits.items()
                 if x in (0, n-1, n-2) and sel in (-1, h)) for h in (0, 1)]
    conditional = sum(bit for (_, _, sel), bit in bits.items() if sel != -1)
    queue, ways = [0], {0: 1}
    stats, ranks = Counter(), Counter()
    before = after = 0
    for done in queue:
        before += sum(not (k & done) for k in prior)
        after += sum(not (k & ~done) for k in later)
        degree = 0
        for k, deps_mask in deps:
            if done & k or deps_mask & ~done:
                continue
            nxt = done+k
            if nxt not in ways:
                ways[nxt] = 0
                queue.append(nxt)
            ways[nxt] += ways[done]
            degree += 1
            stats["conditional"] += bool(k & conditional)
        r, z = ((m & done).bit_count() for m in masks)
        ranks[10*r+z] += 1
        stats["arcs"] += degree
        stats["diamonds"] += comb(degree, 2)
        stats["unequal"] += r != z
        if 0 < r < 7:
            a, c = chart(0, r), chart(1, z)
            stats["halves"] += a[0] != c[0]
            stats["different_graph"] += a != c
    stats.update(ideals=len(ways), nodes=len(g), orders=ways[(1 << len(g))-1])
    found = {**stats, "rank_counts": [[i, j] for i, j in sorted(ranks.items())],
             "single": [ideal_counts(order_spec(key, [h], b))["orders"] for h in (0, 1)]}
    require(found == primary, "paired ideals "+key)
    require(local == {"ideals": len(ways), "width": n+7, "arcs": stats["arcs"],
                      "before": before, "after": after}, "outside permits "+key)
    return stats


def route(g, area, policy, stop=None):
    def rank(e):
        x = e[0]
        head = (-1 if policy == 2 else 1 if policy == 3 else 0)*int(x in area)
        return (head, *(-j for j in e)) if policy == 1 else (head, *e)

    out = children(g)
    counts = {e: len(g[e]) for e in g}
    ready = [(rank(e), e) for e, k in counts.items() if not k]
    heapify(ready)
    peak, path = 0, []
    while ready:
        peak = max(peak, len(ready))
        _, e = heappop(ready)
        path.append(e)
        if e == stop:
            return path, peak
        for z in out[e]:
            counts[z] -= 1
            if not counts[z]:
                heappush(ready, (rank(z), z))
    require(len(path) == len(g) and stop is None, "blocked route")
    return path, peak


def paths(key, b, times):
    s, t, _ = unpack(key)
    n = s+t+4
    g = glue(key, b, times+n+1)
    area = (0, n-2, n-1)
    for policy in range(4):
        seq, peak = route(g, area, policy, (0, 2*times-1, -1))
        undo, back = route(children({e: g[e] for e in seq}), area, policy ^ 1)
        yield seq, undo, {"nodes": len(g), "arcs": sum(map(len, g.values())),
                          "peak_ready": peak, "peak_reverse": back}


def transport(key, b, seq):
    """Track a graph in the h=0 coordinate at A. Check halves in both charts."""
    s, t, bits = unpack(key)
    n = s+t+4
    black = 1 | (3 << (s+1))
    for e, z in zip([*range(1, s), *range(s+3, n-2)], bits, strict=True):
        black |= z << e
    entry = black
    labels = list(range(t-1))
    halves = [0, 0]
    arrivals = []
    outside_half = bc = conditional = 0
    for x, k, h in seq:
        conditional += h >= 0
        if x == 0:
            if h < 0:
                halves[:] = [0, 0]
            else:
                halves[h] = 1
        outside_half += halves[0] != halves[1]
        if h == 1:
            continue
        black ^= (1 << x) | (1 << ((x-1) % n))
        if x == 0 and k % 2:
            black ^= 1 << (n-2)
        if x == s+1 and (b ^ (k % 2)):
            black ^= 1 << (s+2)
        bc += x in (s+1, s+2, s+3)
        if x == n-2 and k % 3 == 0:
            arrivals.append(labels[-1])
        if s+3 < x < n-2:
            j = x-s-3
            labels[j], labels[j-1] = labels[j-1], labels[j]
    half, chord, _, _ = chart(b, bc % 7)
    end = [black, [-1, chord], 2*half, labels]
    return {"work": len(seq), "end": end, "conditional": conditional, "arrivals": arrivals,
            "outside": end[:3] != [entry, [-1, -1], 0], "different_halves": outside_half}
