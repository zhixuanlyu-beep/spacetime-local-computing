"""M43. Predict event predecessors and the transported label without firing a site."""
from math import gcd


def instructions(h):
    return tuple((slot, site) for slot in (0, 1)
                 for site in ("FWFC" if h ^ slot else "FWC"))


def quotas(ring):
    return tuple(3 if x in ring.fast else 2 for x in range(ring.n))


def predecessors(ring, start, controls):
    """One node per predicted (site, occurrence). Counts indexed from zero."""
    sizes = quotas(ring)
    required = [[{} for _ in range(n)] for n in sizes]

    def link(first, second):
        x, k = first
        y, j = second
        required[y][j][x] = max(required[y][j].get(x, 0), k+1)

    for x, n in enumerate(sizes):
        for k in range(1, n):
            link((x, k-1), (x, k))
    for region, h in zip(ring.regions, controls, strict=True):
        sites = {"F": region.fast, "W": region.middle, "C": region.center}
        positions = {j: 0 for j in sites.values()}
        chain = []
        for _, name in instructions(h):
            x = sites[name]
            chain.append((x, positions[x]))
            positions[x] += 1
        for first, second in zip(chain, chain[1:]):
            link(first, second)
        for k in range(2):
            link((region.slow, k), (region.center, k))
        link((region.center, 0), (region.slow, 1))
    for path, count in ((ring.slow, 2), (ring.fast, 3)):
        for i, j in zip(path, path[1:]):
            a, b = (j, i) if (start.black >> i) & 1 else (i, j)
            for k in range(count):
                link((a, k), (b, k))
                if k+1 < count:
                    link((b, k), (a, k+1))
    return tuple(tuple(tuple(sorted(v.items())) for v in track) for track in required)


def frontier(counts, requirements):
    return {x for x, (k, guards) in enumerate(zip(counts, requirements, strict=True))
            if k < len(guards) and all(counts[y] >= m for y, m in guards[k])}


def material_law(ring, start):
    """The interior swaps form one cycle. Return the output-to-input permutation."""
    bits = [(start.black >> x) & 1 for x in ring.fast[:-1]]
    last = len(bits)-1
    inner = list(range(1, last))
    cycle = ([0]+[i for i in inner if bits[i]]+([last] if last else [])
             +[i for i in reversed(inner) if not bits[i]])
    source = max([0]+[i for i, bit in enumerate(bits) if bit])
    sweep = [0]*len(bits)
    for dest, origin in zip(cycle[1:]+cycle[:1], cycle, strict=True):
        sweep[dest] = origin
    return {"cycle": cycle, "source": source,
            "permutation": [sweep[sweep[i]] for i in sweep], "period": len(bits)//gcd(len(bits), 3)}


def predicted_trajectory(law, labels, count):
    history = []
    for _ in range(count):
        history.append(labels[law["source"]])
        labels = tuple(labels[i] for i in law["permutation"])
    return tuple(history), labels


def restore(permutation, values):
    if sorted(permutation) != list(range(len(values))):
        raise ValueError("not a material permutation")
    before = [None]*len(values)
    for i, j in enumerate(permutation):
        before[j] = values[i]
    return tuple(before)
