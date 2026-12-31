"""Finite advice alphabets. Bit i denotes one context, never a source label."""
from functools import lru_cache

BUDGET = 250_000


def ids(mask):
    while mask:
        bit = mask & -mask
        yield bit.bit_length()-1
        mask ^= bit


def clique(edges):
    """A certified (possibly non-maximum) pairwise obstruction."""
    best = 0
    for start, neighbors in enumerate(edges):
        group, left = 1 << start, neighbors
        while left and (group | left).bit_count() > best.bit_count():
            vertex = max(ids(left), key=lambda x: (edges[x] & left).bit_count())
            group |= 1 << vertex
            left &= edges[vertex]
        if group.bit_count() > best.bit_count():
            best = group
    return best


def result(groups, lower, witness, nodes):
    if not witness.bit_count() <= lower <= len(groups):
        raise ArithmeticError("invalid advice bounds")
    return {"bounds": [lower, len(groups)], "clique": list(ids(witness)),
            "tags": [list(ids(g)) for g in groups], "nodes": nodes}


def color(edges, budget=BUDGET):
    """DSATUR with a fixed initial clique. Stop only with a certified interval."""
    n = len(edges)
    witness = clique(edges)
    lower = witness.bit_count()
    start = tuple(1 << i for i in ids(witness))
    todo = ((1 << n)-1) ^ witness

    def select(rest, parts):
        # Most incompatible colors, then most remaining conflicts, then earliest.
        return max(ids(rest), key=lambda i: (sum(bool(g & edges[i]) for g in parts),
                                             (edges[i] & rest).bit_count()))

    def extensions(v, parts, limit):
        b = 1 << v
        for j, g in enumerate(parts):
            if not g & edges[v]:
                yield parts[:j]+(g | b,)+parts[j+1:]
        if len(parts) < limit:
            yield parts+(b,)

    best, rest = start, todo
    while rest:
        v = select(rest, best)
        best = next(extensions(v, best, n))
        rest ^= 1 << v
    nodes = 0

    def decide(rest, parts, banned, limit):
        nonlocal nodes
        if not rest:
            return parts
        if nodes >= budget:
            raise TimeoutError
        nodes += 1
        # Cache each vertex's adjacent colors. Tie breaks and search-node
        # accounting match the direct saturation computation in select().
        v = max(ids(rest), key=lambda i: (banned[i].bit_count(),
                                          (edges[i] & rest).bit_count()))
        remaining = rest ^ (1 << v)
        others = tuple(ids(edges[v] & remaining))
        for c in range(min(len(parts)+1, limit)):
            if banned[v] & (1 << c):
                continue
            nxt = list(banned)
            for i in others:
                nxt[i] |= 1 << c
            branch = list(parts)
            if c == len(parts):
                branch.append(0)
            branch[c] |= 1 << v
            answer = decide(remaining, branch, nxt, limit)
            if answer is not None:
                return answer
        return None

    initial = [sum(1 << c for c, part in enumerate(start) if part & mask) for mask in edges]
    try:
        while lower < len(best):
            solution = decide(todo, start, initial, lower)
            if solution is not None:
                best = solution
                break
            lower += 1
    except TimeoutError:
        pass
    return result(best, lower, witness, nodes)


def cover(columns, budget=BUDGET):
    """Minimum distinct signed programs. Covering a pair need not cover a group."""
    n = len(columns)
    support = {}
    for i, programs in enumerate(columns):
        if not programs:
            raise ValueError("an unreadable context cannot be covered")
        for p in programs:
            support[p] = support.get(p, 0) | (1 << i)
    # Equal and strictly contained supports cannot improve the number of tags.
    representative = {}
    for p in sorted(support):
        representative.setdefault(support[p], p)
    maximal = []
    for mask in sorted(representative, key=lambda x: (-x.bit_count(), x)):
        if not any(mask & other == mask for other in maximal):
            maximal.append(mask)
    options = [[s for s in maximal if s >> v & 1] for v in range(n)]
    universe = (1 << n)-1
    edges = []
    for choices in options:
        union = 0
        for s in choices:
            union |= s
        edges.append(universe ^ union)
    witness = clique(edges)
    lower = witness.bit_count()
    rest, greedy = universe, []
    while rest:
        pick = max(maximal, key=lambda s: (s & rest).bit_count())
        greedy.append(pick)
        rest &= ~pick
    best = tuple(greedy)
    nodes = 0

    @lru_cache(maxsize=50_000)
    def search(rest, limit):
        nonlocal nodes
        if not rest:
            return ()
        if not limit or (witness & rest).bit_count() > limit:
            return None
        if nodes >= budget:
            raise TimeoutError
        nodes += 1
        if max((m & rest).bit_count() for m in maximal)*limit < rest.bit_count():
            return None
        v = min(ids(rest), key=lambda x: len(options[x]))
        unique = set()
        for mask in sorted(options[v], key=lambda s: -(s & rest).bit_count()):
            nxt = rest & ~mask
            if nxt not in unique:
                unique.add(nxt)
                answer = search(nxt, limit-1)
                if answer is not None:
                    return (mask,)+answer
        return None

    try:
        while lower < len(best):
            solution = search(universe, lower)
            if solution is not None:
                best = solution
                break
            lower += 1
    except TimeoutError:
        pass
    finally:
        search.cache_clear()
    parts, rest = [], universe
    for mask in best:
        parts.append(mask & rest)
        rest &= ~mask
    return {**result(parts, lower, witness, nodes), "programs": [representative[s] for s in best],
            "supports": len(representative), "maximal": len(maximal)}
