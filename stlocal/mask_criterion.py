"""M69. Exact phase correction by linear masks or an equal-weight ambiguity."""
from collections import Counter, defaultdict
from functools import lru_cache
from math import comb, isqrt


def rows(n, mask):
    """Index zero denotes parity of the residual count, not a read of b_0."""
    if n < 1 or not 0 <= mask < 1 << n or not mask & 1:
        raise ValueError("requires a received source tag")
    visible = mask | 1 << n
    lost = ((1 << n)-1) ^ mask
    result = {0: lost}
    for i in range(1, n+1):
        if visible >> i & 1:
            result[i] = lost & (5 << (i-1))
    return result


def minimum(basis, target):
    """Minimize number of selected bits and then their integer mask."""
    candidates = {0: 0}
    for i, row in basis.items():
        if row:
            for old, code in tuple(candidates.items()):
                nxt = code | 1 << i
                word = old ^ row
                prev = candidates.get(word)
                if prev is None or (nxt.bit_count(), nxt) < (prev.bit_count(), prev):
                    candidates[word] = nxt
    return candidates.get(target)


def components(n, mask):
    """Hidden equalities across each retained center, independently of GF(2) search."""
    free = {j for j in range(1, n) if not mask >> j & 1}
    edges, pinned = defaultdict(set), set()
    for i in range(1, n+1):
        if i in free:
            continue
        touches = free.intersection((i-1, i+1))
        if len(touches) == 1:
            pinned.update(touches)
        if len(touches) == 2:
            edges[i-1].add(i+1)
            edges[i+1].add(i-1)
    sets = []
    while free:
        start = min(free)
        component, todo = set(), [start]
        while todo:
            k = todo.pop()
            if k not in component:
                component.add(k)
                todo.extend(edges[k])
        free.difference_update(component)
        if not component.intersection(pinned):
            sets.append(sum(1 << i for i in component))
    return sets


def obstruction(n, mask):
    """Return two hidden words with equal syndrome, or a certificate of uniqueness."""
    sets = components(n, mask)
    first = next((x for x in sets if x & 2), 0)
    if not first:
        return None, True
    if first.bit_count() & 1:
        other = next((x for x in sets if x != first and x.bit_count() & 1), 0)
        if not other:
            return None, False
        first |= other
    tail = first
    for _ in range(first.bit_count()//2):
        tail &= tail-1
    return (tail, first ^ tail), False


def witness(n, mask):
    basis = rows(n, mask)
    target = basis[0] & 2
    opt = minimum(basis, target)
    lite = minimum({i: v for i, v in basis.items() if i}, target)
    collision, no_parity = obstruction(n, mask)
    if (opt is None) != (collision is not None) or (lite is not None) != no_parity:
        raise ArithmeticError("failure of the linear criterion")
    if collision is not None:
        x, y = collision
        if (x.bit_count() != y.bit_count() or not (x ^ y) & 2 or
                (x | y) & ~basis[0] or any(((x ^ y) & v).bit_count() & 1 for v in basis.values())):
            raise ArithmeticError("invalid ambiguity")
    return [opt, lite, collision]


@lru_cache(maxsize=None)
def transition(states, retained):
    # Before i: (d_{i-1}, d_i, xor_{j<i} d_j); assume d_0=0,d_1=1.
    out = set()
    for left, v, parity in states:
        if retained and v:
            continue
        for right in ((left,) if retained else (0, 1)):
            out.add((v, right, parity ^ v))
    return frozenset(out)


def probabilities(a, b, length):
    """Integer weights for presence a/b. Last vertex n is always available.

    Each random mask reaches just one set of candidate difference words.
    Counting the words themselves would overcount failing masks.
    """
    if not 0 < a < b or length < 1:
        raise ValueError("expected a nondegenerate rational and a positive length")
    start = frozenset({(0, 1, 0)})
    weights = {start: a}
    den = b
    for n in range(1, length+1):
        full = lite = 0
        for state, mass in weights.items():
            if (0, 0, 0) not in state:
                full += mass
                if (0, 0, 1) not in state:
                    lite += mass
        yield n, full, lite, den
        nxt = Counter()
        for state, mass in weights.items():
            nxt[transition(state, True)] += mass*a
            nxt[transition(state, False)] += mass*(b-a)
        weights, den = nxt, den*b


def check_tail(a, b, n, full, lite, den):
    """At least m complete pairs from index 2, then k disjoint triples."""
    q = b-a
    m = (n-2)//4
    k = (n-2-2*m)//3
    limit = b*b-a*q
    def check(num, upper):
        if abs(num*limit-a*a*den) > upper*limit:
            raise ArithmeticError("recovery probability outside the tail bound")
    first = a*q*(a*q)**m*b**(n-2-2*m)
    odd = a*q*(b**3-q**3)**k*b**(n-2-3*k)
    check(lite, first)
    check(full, first+odd)


def no_hand(n, digits=16):
    """Outward rounding of the all-tags trace distance with inaccessible y."""
    if n < 1 or digits < 1:
        raise ValueError("positive number required")
    scale = 10**digits
    low = high = 0
    for r in range(1, n):
        square = comb(n-1, r)*comb(n-1, r-1)*scale**2
        x = isqrt(square)
        low += x
        high += x+(x*x != square)
    return low, high, scale << (n-1)
