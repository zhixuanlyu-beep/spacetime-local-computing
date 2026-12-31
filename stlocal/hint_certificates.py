"""M66 follow-up. Exact finite certificates on the existing 24-cut table."""
from functools import cache

from .evidence import check
from .hint_solver import ids
from .shared_access import order

BUDGET = 2_000_000


def pack(edges, lower, aim):
    """Branch on a potential clique, bounding additions by a greedy coloring."""
    best, nodes = lower, 0

    def visit(base, rest):
        nonlocal best, nodes
        if nodes >= BUDGET:
            raise TimeoutError
        nodes += 1
        if len(base) > len(best):
            best = base
        if len(best) >= aim or len(base)+rest.bit_count() <= len(best):
            return
        # Each prefix is covered by at most 'used' independent classes.
        sequence, unplaced, used = [], rest, 0
        while unplaced:
            used += 1
            allowed = unplaced
            while allowed:
                bit = allowed & -allowed
                vertex = bit.bit_length()-1
                sequence.append((vertex, used))
                unplaced ^= bit
                allowed &= unplaced & ~edges[vertex]
        for v, bound in reversed(sequence):
            if len(base)+bound <= len(best) or len(best) >= aim:
                return
            visit(base+[v], rest & edges[v])
            rest ^= 1 << v

    try:
        visit([], (1 << len(edges))-1)
    except TimeoutError:
        pass
    return best, nodes


def extend(edges, seed, k):
    """List coloring after giving arbitrary distinct names to the clique."""
    allowed = [(1 << k)-1 for _ in edges]
    parts = [0]*k
    left = (1 << len(edges))-1
    for c, i in enumerate(seed):
        parts[c] = 1 << i
        left ^= 1 << i
        for j in ids(edges[i]):
            allowed[j] &= ~(1 << c)
    nodes = 0

    def visit(rest, choices):
        nonlocal nodes
        if not rest:
            return [list(ids(p)) for p in parts]
        if nodes >= BUDGET:
            raise TimeoutError
        nodes += 1
        v = min(ids(rest), key=lambda i: (choices[i].bit_count(), -(edges[i] & rest).bit_count()))
        if not choices[v]:
            return None
        bit = 1 << v
        others = rest ^ bit
        neighbors = list(ids(others & edges[v]))
        # Two colors allowed on the same remaining vertices are interchangeable
        # in a completion. No further constraints on a color's name exist.
        seen = set()
        options = []
        for c in ids(choices[v]):
            mask = 1 << c
            available = sum(1 << w for w in ids(others) if choices[w] & mask)
            if available not in seen:
                seen.add(available)
                options.append(((available & edges[v]).bit_count(), c))
        for _, c in sorted(options):
            nxt = choices.copy()
            for w in neighbors:
                nxt[w] &= ~(1 << c)
                if not nxt[w]:
                    break
            else:
                parts[c] |= bit
                found = visit(others, nxt)
                if found:
                    return found
                parts[c] ^= bit
        return None

    try:
        found = visit(left, allowed)
    except TimeoutError:
        return "limit", None, nodes
    return ("feasible" if found else "impossible"), found, nodes


def verify_groups(groups, rows, matrix, programs=None):
    ready = [i for i, t in enumerate(rows) if t["words"]]
    check(sorted(v for block in groups for v in block), ready)
    for k, group in enumerate(groups):
        if not group or any(matrix[i][j][0] for i in group for j in group):
            raise ArithmeticError("measurement color error")
        if programs and any(programs[k] not in rows[i]["words"] for i in group):
            raise ArithmeticError("word support error")


def certify(record):
    rows, mat = record["contexts"], record["opposite"]
    ready = [i for i, task in enumerate(rows) if task["words"]]
    edges = [sum(1 << j for j, w in enumerate(ready) if mat[v][w][0] or mat[w][v][0])
             for v in ready]
    first = record["groups"]["all"][0]["advice"]
    words, measurement = first["word"], first["measurement"]
    verify_groups(words["tags"], rows, mat, words["programs"])
    verify_groups(measurement["tags"], rows, mat)
    for i in words["clique"]:
        for j in words["clique"]:
            if i != j and any(p in rows[j]["words"] for p in rows[i]["words"]):
                raise ArithmeticError("common word violates incompatibility")
    check(len(words["clique"]), len(words["tags"]))
    initial = [ready.index(i) for i in measurement["clique"]]
    best = min([measurement["tags"], words["tags"]], key=len)
    bound, nodes = pack(edges, initial, len(best))
    for i in bound:
        for j in bound:
            if i != j and not (edges[i] >> j & 1):
                raise ArithmeticError("bad lower bound")
    steps, lo = [], len(bound)
    while lo < len(best):
        status, solution, work = extend(edges, bound, lo)
        steps.append([lo, status, work])
        if status == "impossible":
            lo += 1
        else:
            if solution:
                best = [[ready[i] for i in part] for part in solution]
                verify_groups(best, rows, mat)
            break
    return {"clique": [ready[i] for i in bound], "bounds": [lo, len(best)],
            "tags": best, "nodes": nodes, "extensions": steps, "words": len(words["tags"])}


def router(contexts):
    """Pure control only. A flag cannot split labels or disturb its inputs."""
    flags = [dict(t["flags"]) for t in contexts]
    words = [{tuple(w) for w in t["words"]} for t in contexts]

    @cache
    def tree(group):
        if not group:
            raise ValueError("empty decoder scope")
        common = set.intersection(*(words[i] for i in group))
        if common:
            return {"word": list(min(common, key=order))}
        head = group[0]
        candidates = sorted(flags[head].items(), key=order)
        tried = set()
        for p, f in candidates:
            if any(p not in flags[i] for i in group):
                continue
            high = tuple(i for i in group if flags[i][p] != f)
            if not high or high in tried:
                continue
            tried.add(high)
            low = tuple(i for i in group if flags[i][p] == f)
            left = tree(low)
            if left:
                right = tree(high)
                if right:
                    return {"flag": [p, f], "children": [left, right]}
        return None

    return tree


def flatten(tree, contexts, group):
    """Verify a branch against every promised input and return its costs."""
    if not tree or not group:
        raise ValueError("no branch for promised group")
    if "word" in tree:
        if any(tree["word"] not in contexts[i]["words"] for i in group):
            raise ArithmeticError("wrong leaf")
        return 1, 0, 0
    p, f = tree["flag"]
    parts = [[], []]
    for i in group:
        v = dict(contexts[i]["flags"])[p]
        parts[v ^ f].append(i)
    a, b = [flatten(node, contexts, block)
            for node, block in zip(tree["children"], parts, strict=True)]
    return a[0]+b[0], a[1]+b[1]+1, 1+max(a[2], b[2])
