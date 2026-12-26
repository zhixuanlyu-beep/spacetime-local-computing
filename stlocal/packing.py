"""M20 packed selection extended to oversized whole graphs and larger catalogs.

Only the catalog and prefix counts cross this interface. Diagnostics do not
supply a decision. No job contents or suffix counts are available here.
"""
from itertools import combinations

from .deployment import structural_cost


def forecast(catalog, counts, limit, scale, exclude=()):
    if (not counts or set(counts) != set(range(len(catalog)))
            or any(type(k) is not int or type(n) is not int or n < 1 for k, n in counts.items())
            or type(limit) is not int or limit <= 0 or type(scale) is not int or scale < 1
            or not set(exclude).issubset(counts)):
        raise ValueError("need a positive forecast for every prefix entry")
    calls = sum(counts.values())
    expected = calls * scale
    size = tuple(len(item.program.gates) for item in catalog)
    cost = tuple(structural_cost(item) for item in catalog)
    if not all(size) or any(r.key != i for i, r in enumerate(catalog)):
        raise ValueError("invalid entry")
    # For a nonempty set, probes cost one per call irrespective of cardinality.
    # Appending in key order preserves lexicographic ties at equal positive size.
    dp = {0: (0, ())}
    steps = 0
    for k in sorted(counts):
        if k in exclude:
            continue
        overhead = expected - (scale*counts[k]-1)*cost[k]
        for weight, (price, keys) in tuple(dp.items()):
            steps += 1
            nxt = weight + size[k]
            if nxt > limit:
                continue
            candidate = price+overhead, keys+(k,)
            if nxt not in dp or candidate < dp[nxt]:
                dp[nxt] = candidate
    delta, weight, keep = min((p+(expected if keys else 0), w, keys)
                              for w, (p, keys) in dp.items())
    check = reference(counts, limit, scale, exclude, size, cost)
    if (delta, weight, keep) != check:
        raise ValueError("forecast disagrees with exhaustive non-dominated sets")
    effort = {"initial_counters": len(catalog), "reads_and_increments": 2*calls,
              "scores": len(counts), "extensions": steps, "terminal": len(dp),
              "copies": len(keep)}
    return {"keep": keep, "sites": weight, "saving": -delta, "effort": effort,
            "selector": sum(effort.values())}


def reference(counts, limit, scale, exclude, size, cost):
    """Removing an individually unprofitable key never increases work or space."""
    freq = {k: n*scale for k, n in counts.items()}
    calls = sum(freq.values())
    cold = sum(n*cost[k] for k, n in freq.items())
    active = sorted(k for k in counts if k not in exclude and size[k] <= limit
                    and freq[k]*cost[k] > cost[k]+calls)
    best = (0, 0, ())
    for r in range(1, len(active)+1):
        for keys in combinations(active, r):
            weight = sum(size[k] for k in keys)
            if weight <= limit:
                installs = sum((1 if k in keys else freq[k])*cost[k] for k in counts)
                best = min(best, (installs + (1+r)*calls - cold, weight, keys))
    return best
