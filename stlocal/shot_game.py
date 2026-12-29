"""M55 finite-shot calibration by summing intervals of binomial counts.

A game state keeps the conservative node AND the exact set of hypotheses
still compatible with all previous frequencies. The latter may only shrink.
"""
from fractions import Fraction
from functools import lru_cache
from math import comb

from .adaptive_study import members

SCALE = 1 << 15  # All probabilities in the sealed table are dyadic.
UNIT = 1 << 64   # Outward rounding of conditional success probabilities.


def counts(lower, upper, n):
    """Convert a closed set of endpoint/interior codes to integer success counts.

    At scale S, 2*k denotes exactly k/S and 2*k+1 the open gap after it.
    """
    low = ((lower//2)*n+(SCALE if lower % 2 else SCALE-1))//SCALE
    high = (((upper+1)//2)*n-upper % 2)//SCALE
    return low, high


@lru_cache(maxsize=8192)
def mass(p, n, low, high):
    """Exact numerator on denominator SCALE**n, endpoints included."""
    if low > high:
        return 0
    if p in (0, SCALE):
        return (SCALE**n if low <= (n if p else 0) <= high else 0)
    # Divide out powers of two first. All divisions in the recurrence are exact.
    common = p & -p
    a, b = p//common, (SCALE-p)//common
    term = comb(n, low)*pow(a, low)*pow(b, n-low)
    total = term
    for k in range(low, high):
        term = term*(n-k)*a//((k+1)*b)
        total += term
    return total << ((common.bit_length()-1)*n)


def outcomes(predictions, alive, margin):
    """Partition [0,1], keeping singleton endpoints where ties are excluded."""
    changes = {0: 0, 2*SCALE+1: 0}
    for j in members(alive):
        p = predictions[j]
        start = max(0, 2*(p-margin)+1)
        end = min(2*SCALE+1, 2*(p+margin))
        for pos in (start, end):
            changes[pos] = changes.get(pos, 0) ^ (1 << j)
    active, begin = 0, 0
    for pos in sorted(changes):
        if pos > begin and active:
            yield begin, pos-1, active
        active ^= changes[pos]
        begin = pos
    if active:
        raise ArithmeticError("unbalanced interval sweep")


class Sampler:
    """Success DP for one fixed policy. No stochastic simulation or threshold smoothing."""

    def __init__(self, observer, budget):
        self.observer = observer
        self.budget = budget
        self.margin = int(observer.gap*SCALE/2)
        if 2*self.margin != observer.gap*SCALE:
            raise ArithmeticError("inexact margin")
        self.actions = observer.choices[budget]["actions"]
        self.root = (observer.full, observer.full, budget)
        self.values = {}
        self.nodes = {}

    def node(self, key):
        if key in self.nodes:
            return self.nodes[key]
        current, alive, left = key
        step = self.budget-left
        o = self.observer
        if step < len(o.initial):
            q = o.initial[step]
        else:
            q = o.questions[self.actions[f"{current:x}/{left}"]]
        if q not in self.values:
            scaled = [SCALE*Fraction(o.table[q][i]) for i in o.ids]
            if any(p.denominator != 1 for p in scaled):
                raise ArithmeticError("inexact Bernoulli parameter")
            self.values[q] = [int(p) for p in scaled]
        groups = o.maximal(q, current)
        paths = []
        for low, high, kept in outcomes(self.values[q], alive, self.margin):
            target = next(g for g in groups if g & kept == kept)
            dest = (target, kept, left-1)
            if paths and paths[-1][2] == dest and paths[-1][1]+1 == low:
                paths[-1] = (paths[-1][0], high, dest)
            else:
                paths.append((low, high, dest))
        self.nodes[key] = (q, paths)
        return self.nodes[key]

    def bounds(self, index, n, *, early=False):
        """Enclose success within [lo,hi]/UNIT. Early mode may only prove failure."""
        if type(n) is not int or n < 1:
            raise ValueError("positive sample size required")
        if index not in range(len(self.observer.ids)):
            raise ValueError("unknown behavior")
        truth = 1 << index
        exponent = 15*n

        @lru_cache(None)
        def visit(key):
            current, alive, left = key
            if not alive & truth:
                return 0, 0
            if current.bit_count() == 1:
                return UNIT, UNIT
            if not left:
                raise ArithmeticError("policy ended without identifying a behavior")
            q, paths = self.node(key)
            p = self.values[q][index]
            if early:
                low, high = counts(max(0, 2*(p-self.margin)+1),
                                   min(2*SCALE, 2*(p+self.margin)-1), n)
                first = mass(p, n, low, high)
                if first*100 < (99 << exponent):
                    return 0, -((-first*UNIT) >> exponent)
            lo = hi = 0
            for a, b, child in paths:
                if not child[1] & truth:
                    continue
                low, high = counts(a, b, n)
                if low > high:
                    continue
                chance = mass(p, n, low, high)
                if not chance:
                    continue
                x, y = visit(child)
                lo += x*chance
                hi += y*chance
            return lo >> exponent, -((-hi) >> exponent)

        return visit(self.root)
