"""M71. Exact future-aware planning over a downwards closed finite store."""
from functools import lru_cache

from .binding_cache import INDEX, LABELS, MAX, SIZE, STATES

INF = 1 << 100


def with_level(x, i, level):
    return INDEX[x[:i]+(level,)+x[i+1:]]


PREV = tuple(tuple(with_level(s, i, w-1) for i, w in enumerate(s) if w) for s in STATES)
TOP = tuple(tuple(with_level(s, i, bound) for s in STATES) for i, bound in enumerate(MAX))


@lru_cache(maxsize=256)
def tariff(budget, rent, key):
    return tuple(rent*SIZE[i]+LABELS[i]+2*int(s[key] > 0) if SIZE[i] <= budget else INF
                 for i, s in enumerate(STATES))


def lower(values):
    """At each potential upper limit keep the best affordable smaller state."""
    arg = list(range(len(values)))
    for i, previous in enumerate(PREV):
        for j in previous:
            if values[j] < values[i] or values[j] == values[i] and arg[j] < arg[i]:
                values[i], arg[i] = values[j], arg[j]
    return arg


def oracle(tasks, jobs, budget, rent):
    """The upper limit after request i is the entering state with i freely raised.

    Future information is used only by this comparator. Other keys may be
    dropped or demoted. There is no prefetch and no implicit resurrection.
    """
    future = [0]+[INF]*(len(STATES)-1)
    steps = []
    for key, price, _ in reversed(jobs):
        raw = [a+b for a, b in zip(future, tariff(budget, rent, key), strict=True)]
        best = lower(raw)
        steps.append(best)
        task = tasks[key]
        live, load = task["live"], task["P"]
        cost = (price+load+live, load+live, live)
        future = [cost[s[key]]+raw[hi] for s, hi in zip(STATES, TOP[key], strict=True)]
    path, index = [], 0
    for (key, _, _), policy in zip(jobs, reversed(steps), strict=True):
        index = policy[TOP[key][index]]
        path.append(index)
    if index:
        raise ArithmeticError("terminal state leaked")
    return future[0], path


def abundant(tasks, jobs, rent):
    """Independent intervals at unconstrained capacity, including negative answers."""
    last, cost = {}, 0
    for j, (i, c, _) in enumerate(jobs):
        task = tasks[i]
        load = task["P"]
        cost += c+load+task["live"]
        if i in last:
            gap = j-last[i]
            cert = c-2-gap*(1+rent)
            extra = load-gap*rent*task["g"]
            cost -= max(0, cert, cert+extra)
        last[i] = j
    return cost
