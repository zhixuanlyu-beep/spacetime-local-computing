"""M71 supplement. A finite transducer for all four-wire calibration supports."""
from collections import deque
from fractions import Fraction
from functools import lru_cache
from itertools import combinations

from .sign_learning import fits
from .sign_material import PARITIES

ZERO = (0,)


@lru_cache(maxsize=32768)
def extend(space, column):
    if column in space:
        return space
    return tuple(sorted(space+tuple(x ^ column for x in space)))


def advance(state, right):
    # i in {0,1,2} is the position mod 3. Decisions through position k-1
    # are closed; k needs only the new neighboring flag at k+1.
    left, received, i, small, span = state
    if not received:
        ports = (1, 4, 2)  # position 0 mod 3 is the low bucket
        x = 8 | (ports[i-1] if left else 0) | (ports[(i+1) % 3] if right else 0)
        span = extend(span, 2*x)
    return received, right, (i+1) % 3, False, span


def reachable():
    """Breadth first so every table has a shortest physical realization."""
    states, queue, supports, edges = [], deque(), {}, []
    index = {}
    def add(st, n, mask):
        if st not in index:
            index[st] = len(states)
            states.append((st, n, mask))
            queue.append(index[st])
        return index[st]
    for a in (0, 1):
        first = 2*(8+2*a)+1
        add((0, a, 2, True, (0, first)), 2, 1)
    while queue:
        here = queue.popleft()
        state, k, mask = states[here]
        row = []
        for right in (0, 1):
            nxt = advance(state, right)
            extended = mask | (state[1] << k)
            row.append(add(nxt, k+1, extended))
            if right and not state[3]:
                supports.setdefault(nxt[-1], (k+1, extended))
        edges.append(row)
    if len(edges) != len(states):
        raise ArithmeticError("incomplete closure")
    return supports, {"states": states, "edges": edges}


def conflict(a, b):
    return any((word ^ 1) in b for word in a)


def palette(family):
    """Find the minimum linear codebook and a lower bound for arbitrary maps."""
    goals = sorted((v for v in family if 1 not in v), key=lambda s: (-len(s), s))
    choices = [set(fits(s)) for s in goals]
    for length in range(1, 16):
        cover = next((c for c in combinations(PARITIES, length) if
                      all(not opts.isdisjoint(c) for opts in choices)), None)
        if cover:
            break
    else:
        raise ArithmeticError("unsupported positive sign")
    def clique(remaining, size):
        if not size:
            return []
        for i, left in enumerate(remaining):
            if len(remaining)-i < size:
                break
            rest = [s for s in remaining[i+1:] if conflict(left, s)]
            tail = clique(rest, size-1)
            if tail is not None:
                return [left]+tail
        return None
    return cover, clique(goals, len(cover))


def costs(family):
    options = {u: set(fits(u)) for u in family}

    @lru_cache(None)
    def decide(D, S):
        survivors = [u for u in family if len(u) == D and set(S).issubset(u)]
        if not survivors:
            raise ArithmeticError("no reachable model")
        if all(1 in u for u in survivors):
            return -1
        shared = set(PARITIES).intersection(*(options[u] for u in survivors))
        if shared:
            return min(shared, key=PARITIES.index)
        return 0

    details = []
    for U, device in family.items():
        D = len(U)
        space = {}

        @lru_cache(None)
        def time(S):
            decision = decide(D, S)
            if decision:
                if decision == -1 and 1 not in U or decision > 0 and decision not in options[U]:
                    raise ArithmeticError("false safe stop")
                duration = Fraction(0)
            else:
                if S == U:
                    raise ArithmeticError("full support still undecided")
                duration = (D+sum(time(extend(S, x)) for x in U if x not in S))/(D-len(S))
            space[S] = (decision, duration)
            return duration

        via_catalogue = time(ZERO)
        rank = sum((Fraction(D, D-(1 << j)) for j in range(D.bit_length()-1)), Fraction(0))
        coupon = sum(Fraction(D, j) for j in range(1, D+1))
        if not 0 <= via_catalogue <= rank <= coupon:
            raise ArithmeticError("unsafe early calibration")
        rows = [[s, d, t.numerator, t.denominator] for s, (d, t) in sorted(space.items())]
        details.append({"pairs": U, "first": device, "fits": sorted(options[U]),
                        "expect": [str(t) for t in (coupon, rank, via_catalogue)], "tree": rows})
        time.cache_clear()
    return details
