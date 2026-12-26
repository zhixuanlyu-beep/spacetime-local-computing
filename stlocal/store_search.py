"""Exact finite static-store benchmark for the post-primary M36 analysis.

Each row holds alternative arcs (end, key, multiplicity, call fee, loading fee).
Rows follow task order. Key -1 can only be loaded temporarily. A proof is a
preorder list. A positive code branches on key code-1 (include then exclude).
A nonpositive code certifies the current region by the multiplier -code.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Problem:
    paths: tuple
    sizes: tuple
    installs: tuple
    uses: tuple
    min_calls: int
    parent: int


def problem(rows, sizes, parent):
    if not rows or parent < 0 or any(w <= 0 for w in sizes):
        raise ValueError("empty path or bad store")
    uses = [0]*len(sizes)
    charges = [0]*len(sizes)
    needed = [0]*(len(rows)+1)
    for i in reversed(range(len(rows))):
        if not rows[i]:
            raise ValueError("dead end")
        for j, key, m, call, load in rows[i]:
            if not i < j <= len(rows) or key < -1 or key >= len(sizes) or min(m, call, load) < 1:
                raise ValueError("invalid task arc")
            if key >= 0:
                if charges[key] not in (0, load):
                    raise ValueError("ambiguous installation")
                charges[key] = load
                uses[key] += m
        needed[i] = min(m+needed[j] for j, _, m, *_ in rows[i])
    if any(v == 0 for v in uses):
        raise ValueError("useless key")
    return Problem(tuple(map(tuple, rows)), tuple(sizes), tuple(charges), tuple(uses), needed[0], parent)


def compute(p, held):
    cost = [0]*(len(p.paths)+1)
    access = 1+len(held) if held else 0
    for i in reversed(range(len(p.paths))):
        best = None
        for j, k, m, call, load in p.paths[i]:
            price = cost[j]+m*(call+access+(0 if k in held else load))
            if best is None or price < best:
                best = price
        cost[i] = best
    return cost[0]+p.parent+sum(p.installs[k] for k in held)


def relaxation(p, held, undecided, free, scale):
    # This subproblem covers all completions with nonempty final installed set.
    # Any chosen yet undecided key must pay at least min_calls additional rent.
    access = 1+len(held)
    penalty = [(p.installs[k]+p.min_calls+scale*p.sizes[k]) if k in undecided else 0
               for k in range(len(p.sizes))]
    n = len(p.paths)
    costs, steps = [0]*(n+1), [None]*n
    for i in reversed(range(n)):
        best = None
        for j, key, m, call, load in p.paths[i]:
            extra = 0 if key in held else m*load
            choice = -1
            if key in undecided:
                charge = m*penalty[key]//p.uses[key]
                if charge < extra:
                    extra, choice = charge, key
            price = costs[j]+m*(call+access)+extra
            if best is None or price < best:
                best = price
                steps[i] = (j, choice, m)
        costs[i] = best
    selected = {}
    at = 0
    while at < n:
        at, k, count = steps[at]
        if k >= 0:
            selected[k] = selected.get(k, 0)+count
    value = p.parent+sum(p.installs[k] for k in held)+costs[0]-scale*free
    return value, selected


def optimum(p, cap, *, multipliers=(0, 50, 100, 200, 400, 750, 1200, 2000, 3000, 5000)):
    if type(cap) is not int or cap < 0 or not multipliers or multipliers[0] != 0 or any(
            type(v) is not int or v < 0 for v in multipliers):
        raise ValueError("bad budget or multiplier")
    keys = frozenset(range(len(p.sizes)))
    best = [compute(p, frozenset()), ()]
    proof = []

    def consider(installed):
        value = compute(p, installed)
        if value < best[0]:
            best[:] = [value, tuple(sorted(installed))]
        return value

    # Feasible incumbents, used only to accelerate exact elimination.
    active, free = frozenset(), cap
    while True:
        trials = [(consider(active | {k}), k) for k in sorted(keys-active) if p.sizes[k] <= free]
        if not trials:
            break
        price, k = min(trials)
        if price >= compute(p, active):
            break
        active, free = active | {k}, free-p.sizes[k]

    def visit(held, undecided, free):
        open_keys = frozenset(k for k in undecided if p.sizes[k] <= free)
        consider(held)
        high, uses = None, None
        for factor in multipliers:
            bound, guessed = relaxation(p, held, open_keys, free, factor)
            if bound >= best[0]:
                proof.append(-factor)
                return
            if high is None or bound > high:
                high = bound
                if guessed:
                    uses = guessed
            elif factor:
                break
            if sum(p.sizes[k] for k in guessed) <= free:
                consider(held | guessed.keys())
                if bound >= best[0]:
                    proof.append(-factor)
                    return
                break
        if not uses:
            raise ArithmeticError("unresolved region without a possible improving key")
        key = max(uses, key=lambda k: (uses[k]*p.installs[k], -k))
        proof.append(key+1)
        pending = open_keys-{key}
        visit(held | {key}, pending, free-p.sizes[key])
        visit(held, pending, free)

    visit(frozenset(), keys, cap)
    return best[0], best[1], proof
